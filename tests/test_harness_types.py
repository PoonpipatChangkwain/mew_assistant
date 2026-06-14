"""Tests for §2 typed harness structures."""

from mew.harness.types import (
    Action,
    Observation,
    StepResult,
    StepStatus,
    Thought,
    ToolCall,
)


def test_toolcall_serializes():
    call = ToolCall(name="calc", arguments={"expression": "1+1"})
    d = call.to_dict()
    assert d["type"] == "tool_call"
    assert d["name"] == "calc"
    assert d["arguments"] == {"expression": "1+1"}


def test_observation_defaults_ok():
    obs = Observation(tool="now", output="2026")
    assert obs.ok is True
    assert obs.error is None
    assert obs.to_dict()["type"] == "observation"


def test_step_result_roundtrip():
    call = ToolCall(name="shell", arguments={"command": "echo hi"})
    action = Action(thought=Thought(text="run"), tool_call=call)
    obs = Observation(tool="shell", output="hi", ok=True)
    step = StepResult(action=action, observation=obs, status=StepStatus.OK)
    d = step.to_dict()
    assert d["status"] == "ok"
    assert d["action"]["tool_call"]["name"] == "shell"
    assert d["observation"]["output"] == "hi"
