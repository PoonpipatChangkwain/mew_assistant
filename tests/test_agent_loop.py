"""Tests for the §3 agent loop using a scripted fake LLM client."""

from mew.config import Config
from mew.harness.environment import Environment
from mew.llm.ollama_client import ChatResult, ToolCallResult
from mew.mechanisms.agent import Agent
from mew.mechanisms.memory.factory import build_memory
from mew.scaling.trace import TraceStore
from mew.tools.builtins import build_default_registry
from mew.tools.permission import PermissionGuard
from mew.tools.sandbox import Sandbox


class FakeClient:
    """Returns scripted ChatResults in order, recording the calls it received."""

    def __init__(self, scripted):
        self._scripted = list(scripted)
        self.calls = []

    def chat(self, messages, tools=None):
        self.calls.append(messages)
        return self._scripted.pop(0)


class FakeStreamingClient(FakeClient):
    """Like FakeClient but supports the streaming path, emitting content as tokens."""

    def chat_stream(self, messages, tools=None, on_token=None):
        result = self.chat(messages, tools=tools)
        if on_token and result.content:
            for ch in result.content:  # emit char-by-char to mimic token streaming
                on_token(ch)
        return result


def _build_agent(tmp_path, scripted):
    sb = Sandbox(tmp_path / "box")
    registry = build_default_registry(sb)
    guard = PermissionGuard(require_confirmation=False)  # auto-allow for tests
    env = Environment(registry, guard)
    memory = build_memory(Config(api_key=None, sandbox_dir=tmp_path), prefer_mem0=False)
    trace = TraceStore(tmp_path / "traces")
    return Agent(FakeClient(scripted), env, memory, trace_store=trace)


def test_direct_answer_no_tools(tmp_path):
    agent = _build_agent(tmp_path, [ChatResult(content="สวัสดีค่ะพี่!")])
    result = agent.run_turn("สวัสดี")
    assert result.reply == "สวัสดีค่ะพี่!"
    assert result.used_tools is False
    assert result.trace_path is not None


def test_tool_call_then_final(tmp_path):
    scripted = [
        ChatResult(content="", tool_calls=[
            ToolCallResult(name="calc", arguments={"expression": "21 * 2"})
        ]),
        ChatResult(content="คำตอบคือ 42 ค่ะ"),
    ]
    agent = _build_agent(tmp_path, scripted)
    result = agent.run_turn("21 คูณ 2 เท่าไหร่")
    assert result.used_tools is True
    assert "42" in result.reply
    assert len(result.steps) == 1
    assert result.steps[0].observation.ok is True
    assert "42" in result.steps[0].observation.output


def test_streaming_path_emits_tokens_and_runs_tools(tmp_path):
    scripted = [
        ChatResult(content="", tool_calls=[
            ToolCallResult(name="calc", arguments={"expression": "6 * 7"})
        ]),
        ChatResult(content="ได้ 42 ค่ะ"),
    ]
    sb = Sandbox(tmp_path / "box")
    env = Environment(build_default_registry(sb), PermissionGuard(require_confirmation=False))
    memory = build_memory(Config(api_key=None, sandbox_dir=tmp_path), prefer_mem0=False)
    agent = Agent(FakeStreamingClient(scripted), env, memory, trace_store=TraceStore(tmp_path / "t"))

    tokens: list[str] = []
    result = agent.run_turn("6 คูณ 7", on_token=tokens.append)

    assert result.used_tools is True          # tool still executed through the stream path
    assert "42" in result.reply
    assert "".join(tokens) == "ได้ 42 ค่ะ"     # final answer streamed token-by-token


def test_unknown_tool_is_handled(tmp_path):
    scripted = [
        ChatResult(content="", tool_calls=[
            ToolCallResult(name="does_not_exist", arguments={})
        ]),
        ChatResult(content="ขอโทษค่ะ ทำไม่ได้"),
    ]
    agent = _build_agent(tmp_path, scripted)
    result = agent.run_turn("ทำอะไรสักอย่าง")
    assert result.steps[0].observation.ok is False
    assert result.steps[0].observation.error == "tool_not_found"
