from dataclasses import dataclass
import json


@dataclass(frozen=True)
class StreamChunk:
    content: str
    done: bool
    error: str | None
    output_tokens: int | None


def parse_stream_line(line: bytes | str) -> StreamChunk | None:
    if isinstance(line, bytes):
        try:
            line = line.decode("utf-8")
        except UnicodeDecodeError as e:
            raise ValueError(f"Failed to decode stream line as UTF-8: {e}") from e

    stripped_line = line.strip()
    if not stripped_line:
        return None

    try:
        data = json.loads(stripped_line)
    except json.JSONDecodeError as e:
        raise ValueError(f"Failed to parse JSON from stream line: {e}") from e

    if not isinstance(data, dict):
        raise ValueError("Stream line JSON is not a dictionary")

    error_value = data.get("error")
    if error_value is not None:
        return StreamChunk(
            content="",
            done=True,
            error=str(error_value),
            output_tokens=None
        )

    message_obj = data.get("message")
    if isinstance(message_obj, dict):
        content = message_obj.get("content")
        if content is None:
            content = ""
    else:
        content = ""

    done = bool(data.get("done", False))
    output_tokens = None
    if done and "eval_count" in data:
        try:
            eval_count = data["eval_count"]
            if not isinstance(eval_count, int):
                raise ValueError("eval_count is not an integer")
            output_tokens = eval_count
        except (TypeError, ValueError):
            pass

    return StreamChunk(
        content=content,
        done=done,
        error=None,
        output_tokens=output_tokens
    )


def build_chat_body(
    model: str,
    messages: list,
    num_predict: int,
    temperature: float = 0.6,
    num_ctx: int = 4096,
    json_schema: dict | None = None
) -> dict:
    if not isinstance(model, str) or not model:
        raise ValueError("model must be a non-empty string")

    if not isinstance(num_predict, int) or num_predict < 1:
        raise ValueError("num_predict must be an integer >= 1")

    messages_copy = list(messages)

    body: dict = {
        "model": model,
        "messages": messages_copy,
        "stream": True,
        "think": False,
        "keep_alive": "10m",
        "options": {
            "num_predict": num_predict,
            "temperature": temperature,
            "num_ctx": num_ctx
        }
    }

    if json_schema is not None:
        body["format"] = json_schema

    return body


def parse_model_list(data: dict) -> list[str]:
    models_list = data.get("models")
    if not isinstance(models_list, list):
        return []

    names = []
    for item in models_list:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if name is None or not isinstance(name, str):
            continue
        names.append(name)

    return sorted(names)
