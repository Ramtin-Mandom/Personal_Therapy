import json

import pytest

from app.ollama_stream import StreamChunk, build_chat_body, parse_model_list, parse_stream_line


def test_parse_content_chunk():
    line = b'{"model":"m","message":{"role":"assistant","content":"Hel"},"done":false}\n'
    assert parse_stream_line(line) == StreamChunk(content="Hel", done=False, error=None, output_tokens=None)


def test_parse_final_chunk():
    line = json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 31})
    assert parse_stream_line(line) == StreamChunk(content="", done=True, error=None, output_tokens=31)


def test_parse_error_chunk():
    chunk = parse_stream_line('{"error":"model not found"}')
    assert chunk.error == "model not found"
    assert chunk.done is True
    assert chunk.content == ""


def test_parse_blank_line_returns_none():
    assert parse_stream_line(b"   \n") is None
    assert parse_stream_line("") is None


def test_parse_invalid_json_raises_value_error():
    with pytest.raises(ValueError):
        parse_stream_line(b"{not json")
    with pytest.raises(ValueError):
        parse_stream_line(b"[1, 2]")


def test_parse_missing_message_is_empty_content():
    assert parse_stream_line('{"done": false}') == StreamChunk("", False, None, None)


def test_build_chat_body_defaults():
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    body = build_chat_body("qwen3.5:9b", msgs, num_predict=120)
    assert body == {
        "model": "qwen3.5:9b",
        "messages": msgs,
        "stream": True,
        "think": False,
        "keep_alive": "10m",
        "options": {"num_predict": 120, "temperature": 0.6, "num_ctx": 4096},
    }
    assert body["messages"] is not msgs


def test_build_chat_body_with_schema():
    schema = {"type": "object"}
    body = build_chat_body("m", [], num_predict=900, temperature=0.2, num_ctx=8192, json_schema=schema)
    assert body["format"] == schema
    assert body["options"] == {"num_predict": 900, "temperature": 0.2, "num_ctx": 8192}


def test_build_chat_body_rejects_bad_values():
    with pytest.raises(ValueError):
        build_chat_body("", [], num_predict=10)
    with pytest.raises(ValueError):
        build_chat_body("m", [], num_predict=0)


def test_parse_model_list():
    data = {"models": [{"name": "qwen3.5:9b", "size": 1}, {"name": "gemma4:12b"}, {"size": 3}]}
    assert parse_model_list(data) == ["gemma4:12b", "qwen3.5:9b"]
    assert parse_model_list({}) == []
