"""Semantic upsert — the "compare new fact vs. old, then overwrite" brain (DD-1).

Mem0 with ``infer=False`` stores every message verbatim, so the long-term store
bloats with duplicates, chit-chat ("Hello world!") and *contradicting* facts that
coexist forever (the classic "allergic to milk" → "not actually allergic" pair).
Turning on Mem0's native ``infer=True`` delegates the ADD/UPDATE/DELETE/NOOP call
to its own prompt, which we can't tune and which proved unreliable here.

This module is our own, inspectable replacement for that decision. Given a new
piece of text and the semantically-nearest existing memories (found by the
embedder), it asks a small LLM one question — *is this a durable fact, and does it
duplicate / supersede anything we already know?* — and returns a typed
:class:`UpsertDecision`. :class:`mew.mechanisms.memory.mem0_store.Mem0Store` then
acts on it via Mem0's ``add`` / ``update`` (overwrite) — no extra coupling.

Kept free of any Mem0 import so it can be unit-tested with a scripted fake judge.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

from ...logging_setup import get_logger

logger = get_logger()

# How many near-neighbours to show the judge, and how similar they must be to
# count as "about the same thing". The score is Mem0/Qdrant's cosine-ish
# similarity; below the threshold we don't even surface the memory as a candidate
# for overwrite (it's a different topic).
SIM_TOP_K = 6
SIM_THRESHOLD = 0.45

# The four moves the judge may pick. Anything else is coerced to "add" (safe:
# never silently drops a write) except an explicit "skip"/"noop".
VALID_ACTIONS = {"add", "update", "noop", "skip"}


class Judge(Protocol):
    """Minimal slice of an LLM client the upsert needs: one non-streaming chat."""

    def chat(self, messages: list[dict[str, Any]]) -> Any:  # returns obj with .content
        ...


@dataclass(frozen=True)
class ExistingMemory:
    """A candidate memory the new text might duplicate or supersede."""

    id: str
    text: str


@dataclass(frozen=True)
class ConsolidationPlan:
    """A one-time clean-up of the whole store: what to delete, what to rewrite."""

    delete_ids: list[str]  # junk + redundant/superseded duplicates to remove
    rewrites: list[tuple[str, str]]  # (id, corrected/merged fact) for kept memories


@dataclass(frozen=True)
class UpsertDecision:
    """What to do with an incoming memory after comparing it to what we know."""

    action: str  # "add" | "update" | "noop" | "skip"
    fact: str = ""  # distilled third-person fact (used for add / update)
    target_id: str | None = None  # which existing memory to overwrite (update)
    reason: str = ""

    @property
    def is_skip(self) -> bool:
        return self.action == "skip"

    @property
    def is_noop(self) -> bool:
        return self.action == "noop"


_SYSTEM_PROMPT = """\
You curate a long-term memory store of DURABLE facts about a single user, for a \
personal assistant. You are given a NEW message (from or about the user) and the \
EXISTING memories that are most semantically similar to it. Decide one action.

Store ONLY lasting facts about the user: identity, preferences, relationships, \
health, work, plans, possessions, habits, important dates. Write each fact as one \
concise third-person sentence beginning with "User ".

Do NOT store (action "skip"): greetings, small talk, questions, commands, test \
strings, code, the assistant's own words, or anything that is not a durable fact \
about the user.

Compare the new fact against the EXISTING memories:
- If an existing memory is about the SAME topic but the new message CORRECTS, \
NEGATES, CHANGES or SUPERSEDES it, choose "update": set target_id to that memory's \
id and fact to the corrected statement. This OVERWRITES the stale memory.
- If an existing memory already captures the same information, choose "noop".
- If it is a durable fact not covered by any existing memory, choose "add".

Respond with ONLY a JSON object, no prose, no code fence:
{"action": "add|update|noop|skip", "target_id": "<id or null>", "fact": "<text or empty>", "reason": "<short>"}\
"""


def _render_existing(existing: list[ExistingMemory]) -> str:
    if not existing:
        return "(none)"
    return "\n".join(f"- id={m.id} | {m.text}" for m in existing)


def _build_messages(new_text: str, existing: list[ExistingMemory]) -> list[dict[str, Any]]:
    user = (
        f"NEW message:\n{new_text}\n\n"
        f"EXISTING similar memories:\n{_render_existing(existing)}"
    )
    return [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def _extract_json(content: str) -> dict[str, Any] | None:
    """Pull the first JSON object out of the model's reply (tolerant of fences)."""
    if not content:
        return None
    text = content.strip()
    # Strip a ```json ... ``` fence if the model added one despite instructions.
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except (json.JSONDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _coerce(parsed: dict[str, Any], existing: list[ExistingMemory]) -> UpsertDecision:
    """Turn the (untrusted) JSON into a safe, validated decision."""
    action = str(parsed.get("action", "")).strip().lower()
    fact = str(parsed.get("fact") or "").strip()
    target_id = parsed.get("target_id")
    target_id = str(target_id).strip() if target_id not in (None, "", "null") else None
    reason = str(parsed.get("reason") or "").strip()

    if action not in VALID_ACTIONS:
        # Unknown verb: default to add if we have a fact, else skip — never crash.
        action = "add" if fact else "skip"

    valid_ids = {m.id for m in existing}
    if action == "update":
        # An update must point at a real candidate; otherwise treat it as a fresh add.
        if target_id not in valid_ids:
            action = "add" if fact else "skip"
            target_id = None
        elif not fact:
            action = "noop"  # nothing to overwrite with
    if action == "add" and not fact:
        action = "skip"

    return UpsertDecision(action=action, fact=fact, target_id=target_id, reason=reason)


def decide_upsert(
    new_text: str,
    existing: list[ExistingMemory],
    judge: Judge,
) -> UpsertDecision:
    """Ask the judge how to fold ``new_text`` into the store. Never raises.

    On any judge/parse failure returns ``action="add"`` with the raw text so the
    write is preserved (memory must not silently drop data) — the caller logs it.
    """
    try:
        result = judge.chat(_build_messages(new_text, existing))
        content = getattr(result, "content", "") or ""
    except Exception as exc:  # noqa: BLE001 - judge failure must not lose the write
        logger.warning("Upsert judge call failed: %s", exc)
        return UpsertDecision(action="add", fact=new_text, reason="judge_error")

    parsed = _extract_json(content)
    if parsed is None:
        logger.warning("Upsert judge returned no parsable JSON; storing verbatim")
        return UpsertDecision(action="add", fact=new_text, reason="unparsable")
    return _coerce(parsed, existing)


_CONSOLIDATE_PROMPT = """\
You are cleaning up a personal assistant's long-term memory store. You are given \
the FULL list of stored memories, each with an id. Produce a clean-up plan.

DELETE a memory (list its id under "delete") when it is:
- not a durable fact about the user (greetings, test strings like "Hello world!", \
the assistant's own words like "I am a large language model", small talk), or
- redundant: several memories state the same thing, or an older memory has been \
SUPERSEDED/CORRECTED/NEGATED by a newer one. Keep exactly ONE memory per fact \
(the most correct / most recent) and delete the rest.

REWRITE a kept memory (list {id, fact}) only if its wording should be merged or \
corrected to reflect the final truth. Leave good memories untouched (do not list them).

Respond with ONLY this JSON, no prose, no code fence:
{"delete": ["id", ...], "rewrite": [{"id": "id", "fact": "text"}, ...]}\
"""


def _coerce_plan(parsed: dict[str, Any], known_ids: set[str]) -> ConsolidationPlan:
    """Validate the clean-up JSON, dropping anything that points at unknown ids."""
    raw_delete = parsed.get("delete") or []
    delete_ids = [str(i) for i in raw_delete if str(i) in known_ids]

    rewrites: list[tuple[str, str]] = []
    for item in parsed.get("rewrite") or []:
        if not isinstance(item, dict):
            continue
        rid = str(item.get("id") or "")
        fact = str(item.get("fact") or "").strip()
        if rid in known_ids and fact and rid not in delete_ids:
            rewrites.append((rid, fact))
    return ConsolidationPlan(delete_ids=delete_ids, rewrites=rewrites)


def decide_consolidation(
    memories: list[ExistingMemory],
    judge: Judge,
) -> ConsolidationPlan:
    """Ask the judge for a whole-store clean-up plan. Never raises; on any failure
    returns an empty plan (do nothing) so a bad judge can't wipe the store."""
    if not memories:
        return ConsolidationPlan(delete_ids=[], rewrites=[])
    listing = "\n".join(f"- id={m.id} | {m.text}" for m in memories)
    messages = [
        {"role": "system", "content": _CONSOLIDATE_PROMPT},
        {"role": "user", "content": f"Stored memories:\n{listing}"},
    ]
    try:
        result = judge.chat(messages)
        content = getattr(result, "content", "") or ""
    except Exception as exc:  # noqa: BLE001 - clean-up must never crash the store
        logger.warning("Consolidation judge call failed: %s", exc)
        return ConsolidationPlan(delete_ids=[], rewrites=[])

    parsed = _extract_json(content)
    if parsed is None:
        logger.warning("Consolidation judge returned no parsable JSON; skipping")
        return ConsolidationPlan(delete_ids=[], rewrites=[])
    return _coerce_plan(parsed, {m.id for m in memories})
