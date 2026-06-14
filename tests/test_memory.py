"""Tests for memory: JSON store, USER.md, semantic upsert, and factory fallback."""

from mew.config import Config
from mew.mechanisms.memory.base import SimpleJsonStore
from mew.mechanisms.memory.factory import build_memory
from mew.mechanisms.memory.mem0_store import Mem0Store
from mew.mechanisms.memory.upsert import (
    ExistingMemory,
    decide_upsert,
)
from mew.mechanisms.memory.user_facts import UserFacts


class _Reply:
    """Stand-in for a ChatResult: only ``.content`` is read by the judge."""

    def __init__(self, content: str) -> None:
        self.content = content


class FakeJudge:
    """Returns a scripted JSON reply and records the prompt it was given."""

    def __init__(self, reply: str) -> None:
        self._reply = reply
        self.calls: list[list[dict]] = []

    def chat(self, messages):
        self.calls.append(messages)
        return _Reply(self._reply)


class FakeMem:
    """Records Mem0 add/update/delete/search calls so routing is testable offline."""

    def __init__(self, search_results=None, all_results=None) -> None:
        self._search_results = search_results or []
        self._all_results = all_results or []
        self.added: list[str] = []
        self.updated: list[tuple[str, str]] = []
        self.deleted: list[str] = []

    def search(self, query, *, filters=None, top_k=20, threshold=0.1, **kw):
        return {"results": self._search_results}

    def get_all(self, *, filters=None, top_k=20, **kw):
        return {"results": self._all_results}

    def add(self, text, *, user_id=None, metadata=None, infer=True):
        self.added.append(text)

    def update(self, memory_id, data, metadata=None):
        self.updated.append((memory_id, data))

    def delete(self, memory_id):
        self.deleted.append(memory_id)


def test_json_store_remember_and_recall(tmp_path):
    store = SimpleJsonStore(tmp_path / "mem.json")
    store.remember("พี่ชอบกาแฟดำ", kind="preference")
    store.remember("พี่ทำงานสาย AI")
    hits = store.recall("กาแฟ")
    assert any("กาแฟ" in h for h in hits)


def test_json_store_persists(tmp_path):
    path = tmp_path / "mem.json"
    SimpleJsonStore(path).remember("จำได้นะ")
    reloaded = SimpleJsonStore(path)
    assert "จำได้นะ" in reloaded.all()


def test_json_store_dedupes(tmp_path):
    store = SimpleJsonStore(tmp_path / "mem.json")
    store.remember("ซ้ำ")
    store.remember("ซ้ำ")
    assert store.all().count("ซ้ำ") == 1


def test_user_facts_created_and_appended(tmp_path):
    uf = UserFacts(tmp_path / "USER.md")
    assert uf.read().startswith("# USER.md")
    assert uf.append_note("พี่ชื่อโจ้") is True
    assert "พี่ชื่อโจ้" in uf.read()


# --- semantic upsert (DD-1) --------------------------------------------------

def test_decide_upsert_skips_junk():
    judge = FakeJudge('{"action": "skip", "reason": "greeting"}')
    decision = decide_upsert("Hello world!", [], judge)
    assert decision.is_skip


def test_decide_upsert_overwrites_superseded_fact():
    existing = [ExistingMemory(id="m1", text="User is allergic to cow's milk.")]
    judge = FakeJudge(
        '{"action": "update", "target_id": "m1", '
        '"fact": "User is not allergic to cow\'s milk; a past episode was from expired milk."}'
    )
    decision = decide_upsert("จริงๆ ผมไม่ได้แพ้นมวัว ครั้งก่อนแค่นมหมดอายุ", existing, judge)
    assert decision.action == "update"
    assert decision.target_id == "m1"
    assert "not allergic" in decision.fact


def test_decide_upsert_update_to_unknown_id_becomes_add():
    # The judge points at an id we didn't offer → must not call update blindly.
    judge = FakeJudge('{"action": "update", "target_id": "ghost", "fact": "User likes tea."}')
    decision = decide_upsert("ผมชอบชา", [], judge)
    assert decision.action == "add"
    assert decision.target_id is None


def test_decide_upsert_unparsable_reply_preserves_write():
    judge = FakeJudge("sorry, I cannot do that")
    decision = decide_upsert("User works in AI", [], judge)
    assert decision.action == "add"
    assert decision.fact == "User works in AI"  # never lose the write


def test_mem0_store_upsert_overwrites_in_place():
    mem = FakeMem(search_results=[{"id": "m1", "memory": "User is allergic to cow's milk."}])
    judge = FakeJudge('{"action": "update", "target_id": "m1", "fact": "User is not allergic to milk."}')
    store = Mem0Store(memory=mem, judge=judge)
    store.remember("ไม่ได้แพ้นมแล้ว")
    assert mem.updated == [("m1", "User is not allergic to milk.")]
    assert mem.added == []  # overwrote, did not append a contradicting fact


def test_mem0_store_upsert_skips_junk_without_writing():
    mem = FakeMem()
    judge = FakeJudge('{"action": "skip"}')
    store = Mem0Store(memory=mem, judge=judge)
    store.remember("Hello world!")
    assert mem.added == [] and mem.updated == []


def test_mem0_store_adds_distilled_fact():
    mem = FakeMem()
    judge = FakeJudge('{"action": "add", "fact": "User enjoys traveling to the mountains."}')
    store = Mem0Store(memory=mem, judge=judge)
    store.remember("ผมชอบไปเที่ยวภูเขา")
    assert mem.added == ["User enjoys traveling to the mountains."]


# --- whole-store consolidation ----------------------------------------------

def test_consolidate_deletes_junk_and_merges_duplicates():
    stored = [
        {"id": "a", "memory": "User enjoys traveling to the mountains."},
        {"id": "b", "memory": "Hello world!"},
        {"id": "c", "memory": "I am a large language model, trained by Google."},
        {"id": "d", "memory": "User is allergic to cow's milk."},
        {"id": "e", "memory": "User is not allergic to cow's milk (was joking)."},
    ]
    mem = FakeMem(all_results=stored)
    judge = FakeJudge(
        '{"delete": ["b", "c", "d"], '
        '"rewrite": [{"id": "e", "fact": "User is not allergic to cow\'s milk."}]}'
    )
    store = Mem0Store(memory=mem, judge=judge)
    report = store.consolidate()
    assert report.supported and report.deleted == 3 and report.rewritten == 1
    assert set(mem.deleted) == {"b", "c", "d"}
    assert mem.updated == [("e", "User is not allergic to cow's milk.")]


def test_consolidate_ignores_plan_for_unknown_ids():
    mem = FakeMem(all_results=[{"id": "a", "memory": "User likes tea."}])
    judge = FakeJudge('{"delete": ["ghost"], "rewrite": [{"id": "x", "fact": "nope"}]}')
    report = Mem0Store(memory=mem, judge=judge).consolidate()
    assert report.deleted == 0 and report.rewritten == 0
    assert mem.deleted == [] and mem.updated == []


def test_consolidate_unsupported_without_judge():
    report = Mem0Store(memory=FakeMem()).consolidate()
    assert report.supported is False


def test_factory_falls_back_to_json(tmp_path):
    config = Config(api_key=None, sandbox_dir=tmp_path)
    bundle = build_memory(config, prefer_mem0=False)
    assert bundle.store.backend == "SimpleJsonStore"
    bundle.store.remember("hi")
    ctx = bundle.build_context("hi")
    assert "USER.md" in ctx
