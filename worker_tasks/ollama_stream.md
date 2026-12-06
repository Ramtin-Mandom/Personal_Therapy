Write the Python module `app/ollama_stream.py` (standard library only: json, dataclasses). It holds pure helpers
for talking to a local Ollama server's /api/chat streaming endpoint. No networking in this module.

1. `@dataclass(frozen=True) class StreamChunk` with fields in this order:
   `content: str`, `done: bool`, `error: str | None`, `output_tokens: int | None`.

2. `parse_stream_line(line: bytes | str) -> StreamChunk | None`
   - Decode bytes as UTF-8. If the line is empty or only whitespace, return None.
   - Parse JSON. If parsing fails, or the result is not a dict, raise ValueError.
   - If the dict has an "error" key: return StreamChunk(content="", done=True, error=str(value), output_tokens=None).
   - content = data.get("message", {}).get("content", "") (use "" if message is missing or not a dict, or content is None).
   - done = bool(data.get("done", False)).
   - output_tokens = data["eval_count"] if done and "eval_count" in data (as int), else None.

3. `build_chat_body(model: str, messages: list, num_predict: int, temperature: float = 0.6,
   num_ctx: int = 4096, json_schema: dict | None = None) -> dict`
   - model must be a non-empty string, num_predict must be >= 1, else raise ValueError.
   - Return exactly:
     {"model": model, "messages": list(messages), "stream": True, "think": False, "keep_alive": "10m",
      "options": {"num_predict": num_predict, "temperature": temperature, "num_ctx": num_ctx}}
     and, only when json_schema is not None, also the key "format": json_schema.
   - `messages` must be copied with list(...) so the body does not share the caller's list.

4. `parse_model_list(data: dict) -> list[str]`: from an /api/tags response {"models": [{"name": ...}, ...]},
   return the sorted list of "name" values, skipping entries without a name. Missing "models" returns [].
