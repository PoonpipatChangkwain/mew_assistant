"""The Mew agent — plan → act → observe → repair loop (§3).

For each user turn the agent:
1. builds context (persona + memory) and messages,
2. asks the model; if it requests tools, executes them through the Environment,
   feeds the observations back, and repeats (feedback-driven control),
3. stops when the model answers without tools, or the step budget is hit,
4. applies bounded repair when a tool fails (RepairPolicy),
5. records the whole turn to a TraceStore (§4 shared artifact).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..harness.environment import Environment
from ..harness.types import Action, Observation, StepResult, StepStatus, Thought, ToolCall
from ..llm.ollama_client import ChatResult, LLMError
from ..logging_setup import get_logger
from ..persona import system_prompt
from .memory.factory import MemoryBundle
from .repair import RepairPolicy

logger = get_logger()


@dataclass
class TurnResult:
    """Outcome of one user turn."""

    reply: str
    steps: list[StepResult] = field(default_factory=list)
    trace_path: str | None = None
    used_tools: bool = False


class Agent:
    """Single-agent orchestrator over the LLM + Environment + Memory."""

    def __init__(
        self,
        client: Any,  # any LLM client exposing chat()/chat_stream() → ChatResult
        environment: Environment,
        memory: MemoryBundle,
        max_steps: int = 8,
        max_repair: int = 2,
        trace_store: Any = None,
    ) -> None:
        self.client = client
        self.env = environment
        self.memory = memory
        self.max_steps = max_steps
        self.max_repair = max_repair
        self.trace_store = trace_store
        self.history: list[dict[str, Any]] = []  # rolling conversation (user/assistant)

    def reset(self) -> None:
        self.history.clear()

    # -- message construction --------------------------------------------------
    def _system_message(self, user_text: str) -> dict[str, Any]:
        context = self.memory.build_context(user_text)
        return {"role": "system", "content": system_prompt(context or None)}

    @staticmethod
    def _assistant_toolcall_message(result: ChatResult) -> dict[str, Any]:
        """Rebuild an assistant message carrying the model's tool calls."""
        return {
            "role": "assistant",
            "content": result.content or "",
            "tool_calls": [
                {"function": {"name": tc.name, "arguments": tc.arguments}}
                for tc in result.tool_calls
            ],
        }

    # -- the loop --------------------------------------------------------------
    def _model_call(self, messages, on_token):
        """Call the model, streaming tokens via ``on_token`` when supported."""
        tools = self.env.tool_specs()
        if on_token is not None and hasattr(self.client, "chat_stream"):
            return self.client.chat_stream(messages, tools=tools, on_token=on_token)
        return self.client.chat(messages, tools=tools)

    def run_turn(self, user_text: str, on_token=None) -> TurnResult:
        """Process one user message and return Mew's reply.

        If ``on_token`` is given, assistant content is streamed token-by-token to
        that callback (FR-2). Tool-deciding turns normally carry empty content, so
        in practice only the final answer streams.
        """
        repair = RepairPolicy(max_attempts=self.max_repair)
        trace = self.trace_store.new_trace(user_text) if self.trace_store else None
        if trace:
            trace.add({"type": "user", "text": user_text})

        self.history.append({"role": "user", "content": user_text})
        messages = [self._system_message(user_text), *self.history]
        steps: list[StepResult] = []
        used_tools = False

        try:
            for _ in range(self.max_steps):
                result = self._model_call(messages, on_token)

                if not result.wants_tools:
                    reply = result.content.strip() or "..."
                    self.history.append({"role": "assistant", "content": reply})
                    self._remember(user_text)
                    if trace:
                        trace.add({"type": "assistant", "text": reply})
                    return self._finish(reply, steps, trace, used_tools)

                used_tools = True
                messages.append(self._assistant_toolcall_message(result))

                for tc in result.tool_calls:
                    step = self._execute_step(tc, repair, trace, result.content)
                    steps.append(step)
                    messages.append(
                        {"role": "tool", "name": tc.name, "content": step.observation.output}
                    )

            # Step budget exhausted — ask the model for a final summary, no tools.
            reply = self._force_final(messages)
            self.history.append({"role": "assistant", "content": reply})
            if trace:
                trace.add({"type": "assistant", "text": reply, "note": "step_budget_reached"})
            return self._finish(reply, steps, trace, used_tools)

        except LLMError as exc:
            reply = f"ขอโทษนะพี่ มิวเชื่อมต่อโมเดลไม่ได้ตอนนี้ 😣 ({exc})"
            if trace:
                trace.add({"type": "error", "text": str(exc)})
            return self._finish(reply, steps, trace, used_tools)

    def _execute_step(self, tc, repair: RepairPolicy, trace, thought_text: str = "") -> StepResult:
        """Execute one tool call into a fully-typed StepResult, applying repair."""
        call = ToolCall(name=tc.name, arguments=tc.arguments, call_id=tc.call_id)
        thought = (thought_text or "").strip() or f"เรียกใช้ {tc.name}"
        action = Action(thought=Thought(text=thought), tool_call=call)
        observation = self.env.execute(call)

        if observation.ok:
            repair.record_success(tc.name)
            status = StepStatus.OK
        elif observation.error == "denied_by_user":
            status = StepStatus.DENIED
        else:
            count = repair.record_failure(tc.name)
            status = StepStatus.FAILED
            if repair.exhausted(tc.name):
                # Bounded repair done: tell the model to stop retrying and ask the user.
                observation = Observation(
                    tool=observation.tool,
                    output=(
                        observation.output
                        + f"\n(ลองแก้ {count} ครั้งแล้วยังไม่ได้ — อย่ารันซ้ำ "
                        "ให้สรุปปัญหาและถามผู้ใช้)"
                    ),
                    ok=False,
                    error=observation.error,
                )

        step = StepResult(action=action, observation=observation, status=status)
        if trace:
            trace.add(step.to_dict())
        return step

    def _force_final(self, messages: list[dict[str, Any]]) -> str:
        """Ask for a final answer without tools after the step budget is reached."""
        messages.append(
            {
                "role": "user",
                "content": "ช่วยสรุปผลลัพธ์ที่ได้ตอนนี้ให้หน่อยนะ (ไม่ต้องเรียกเครื่องมือเพิ่ม)",
            }
        )
        try:
            final = self.client.chat(messages)  # no tools
            return final.content.strip() or "มิวทำได้ถึงเท่านี้ก่อนนะพี่"
        except LLMError:
            return "มิวทำหลายขั้นแล้วแต่ยังไม่จบ ลองบอกใหม่อีกทีนะพี่"

    def _remember(self, user_text: str) -> None:
        """Persist the user's message as an event memory (best-effort)."""
        text = user_text.strip()
        if 3 < len(text) < 500:
            self.memory.store.remember(text, kind="event")

    def _finish(self, reply, steps, trace, used_tools) -> TurnResult:
        trace_path = None
        if trace and self.trace_store:
            saved = self.trace_store.save(trace)
            trace_path = str(saved) if saved else None
        return TurnResult(reply=reply, steps=steps, trace_path=trace_path, used_tools=used_tools)
