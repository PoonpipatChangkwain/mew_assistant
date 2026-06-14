"""Tests for the text-protocol tool-calling fallback (DD-4)."""

from mew.llm import text_protocol
from mew.llm.ollama_client import OllamaClient

SPECS = [
    {
        "type": "function",
        "function": {
            "name": "calc",
            "description": "คำนวณนิพจน์",
            "parameters": {
                "type": "object",
                "properties": {"expression": {"type": "string", "description": "นิพจน์"}},
                "required": ["expression"],
            },
        },
    }
]


# -- pure helpers --------------------------------------------------------------
def test_instructions_list_tools_and_args():
    text = text_protocol.build_tool_instructions(SPECS)
    assert "calc" in text
    assert "expression" in text
    assert "จำเป็น" in text  # required flag rendered


def test_parse_fenced_json_call():
    content = 'จะคำนวณให้นะ\n```json\n{"tool": "calc", "arguments": {"expression": "2+2"}}\n```'
    text, calls = text_protocol.parse_response(content)
    assert len(calls) == 1
    assert calls[0] == {"name": "calc", "arguments": {"expression": "2+2"}}
    assert "```" not in text  # the JSON block is stripped from the visible text


def test_parse_bare_object():
    text, calls = text_protocol.parse_response('{"tool": "calc", "arguments": {"expression": "1"}}')
    assert calls[0]["name"] == "calc"
    assert text == ""


def test_parse_object_embedded_in_prose():
    content = 'ขอลองดูนะ {"name": "calc", "arguments": {"expression": "9*9"}} เดี๋ยวบอกผล'
    text, calls = text_protocol.parse_response(content)
    assert calls[0]["arguments"]["expression"] == "9*9"
    assert "ขอลองดูนะ" in text and "เดี๋ยวบอกผล" in text


def test_parse_array_multiple_calls():
    content = '[{"tool": "a", "arguments": {}}, {"tool": "b", "arguments": {"x": 1}}]'
    _, calls = text_protocol.parse_response(content)
    assert [c["name"] for c in calls] == ["a", "b"]


def test_plain_text_is_not_a_tool_call():
    text, calls = text_protocol.parse_response("สวัสดีค่ะพี่ วันนี้สบายดีไหม")
    assert calls == []
    assert text == "สวัสดีค่ะพี่ วันนี้สบายดีไหม"


def test_json_without_tool_key_is_ignored():
    # A JSON object that isn't a tool call shouldn't be treated as one.
    text, calls = text_protocol.parse_response('นี่คือตัวอย่าง {"foo": 1, "bar": 2}')
    assert calls == []


def test_transcript_flattens_tool_messages():
    messages = [
        {"role": "system", "content": "เปอร์โซนา"},
        {"role": "user", "content": "2+2"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "calc", "arguments": {"expression": "2+2"}}}],
        },
        {"role": "tool", "name": "calc", "content": "4"},
    ]
    out = text_protocol.to_text_protocol_messages(messages, SPECS)
    roles = [m["role"] for m in out]
    assert "tool" not in roles  # role:tool flattened away
    assert all("tool_calls" not in m for m in out)
    assert "calc" in out[0]["content"]  # instructions appended to system
    # the assistant action is echoed as protocol JSON
    assert any(m["role"] == "assistant" and "calc" in m["content"] for m in out)
    # the tool result became user text
    assert any(m["role"] == "user" and "ผลลัพธ์จากเครื่องมือ calc" in m["content"] for m in out)


def test_transcript_merges_consecutive_same_role():
    messages = [
        {"role": "user", "content": "ทำสองอย่าง"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {"function": {"name": "a", "arguments": {}}},
                {"function": {"name": "b", "arguments": {}}},
            ],
        },
        {"role": "tool", "name": "a", "content": "ok-a"},
        {"role": "tool", "name": "b", "content": "ok-b"},
    ]
    out = text_protocol.to_text_protocol_messages(messages, SPECS)
    # the two tool results (both -> user) are merged into one user message
    user_msgs = [m for m in out if m["role"] == "user" and "ผลลัพธ์" in m["content"]]
    assert len(user_msgs) == 1
    assert "ok-a" in user_msgs[0]["content"] and "ok-b" in user_msgs[0]["content"]


# -- client integration --------------------------------------------------------
_TEMPLATE_ERROR = RuntimeError(
    "llama-server process has terminated: exit status 1: error: Unable to "
    "generate parser for this template. unknown test 'tool_calls'"
)


class FakeOllama:
    """Stands in for the ``ollama.Client``: scripted per-call behavior."""

    def __init__(self, script):
        self._script = list(script)
        self.calls = []

    def chat(self, model, messages, tools=None, stream=False):
        self.calls.append({"messages": messages, "tools": tools, "stream": stream})
        behavior = self._script.pop(0)
        if isinstance(behavior, Exception):
            raise behavior
        if stream:
            return iter([{"message": {"content": behavior}}])
        return {"message": {"content": behavior}}


def _client_with(script):
    client = OllamaClient(api_key=None, model="gemma:2b")
    client._client = FakeOllama(script)
    return client


def test_chat_falls_back_to_text_protocol_on_template_error():
    client = _client_with([_TEMPLATE_ERROR, '{"tool": "calc", "arguments": {"expression": "2+2"}}'])
    result = client.chat([{"role": "user", "content": "2+2"}], tools=SPECS)

    assert client._force_text_protocol is True
    assert result.wants_tools
    assert result.tool_calls[0].name == "calc"
    assert result.tool_calls[0].arguments == {"expression": "2+2"}
    # second (fallback) call must not pass native tools
    assert client._client.calls[1]["tools"] is None


def test_text_protocol_mode_is_sticky_after_first_failure():
    client = _client_with([_TEMPLATE_ERROR, '{"tool": "calc", "arguments": {}}', "เสร็จแล้วค่ะ"])
    client.chat([{"role": "user", "content": "go"}], tools=SPECS)  # triggers fallback
    result = client.chat([{"role": "user", "content": "next"}], tools=SPECS)  # should skip native
    # only the first turn hit native (and raised); the rest went straight to text-protocol
    assert result.content == "เสร็จแล้วค่ะ"
    assert result.wants_tools is False
    assert all(c["tools"] is None for c in client._client.calls[1:])


def test_streaming_suppresses_tool_json_but_emits_final_text():
    client = _client_with([_TEMPLATE_ERROR, "สวัสดีค่ะพี่!"])
    tokens: list[str] = []
    result = client.chat_stream(
        [{"role": "user", "content": "hi"}], tools=SPECS, on_token=tokens.append
    )
    # final answer (no tool call) is surfaced to the user
    assert result.wants_tools is False
    assert "".join(tokens) == "สวัสดีค่ะพี่!"


def test_streaming_tool_call_json_is_not_leaked_to_user():
    client = _client_with([_TEMPLATE_ERROR, '{"tool": "calc", "arguments": {"expression": "2+2"}}'])
    tokens: list[str] = []
    result = client.chat_stream(
        [{"role": "user", "content": "2+2"}], tools=SPECS, on_token=tokens.append
    )
    assert result.wants_tools  # parsed as a tool call
    assert tokens == []  # the JSON was NOT streamed to the user
