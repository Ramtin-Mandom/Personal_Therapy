import re
import json

class ReplyError(ValueError):
    pass

def sanitize_reply(text: str, max_chars: int) -> str:
    # a. Remove every <think>...</think> block (non-greedy, across newlines, case-insensitive)
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL | re.IGNORECASE)
    
    # b. Replace "\r\n" and "\r" with "\n"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    
    # c. Remove control characters: every character with code < 32 except "\n" and "\t", and code 127
    def remove_control(match):
        char = match.group(0)
        if char in ("\n", "\t"):
            return char
        return ""
    text = re.sub(r"[\x00-\x1f\x7f]", remove_control, text)
    
    # d. Remove markdown
    # Remove leading "#" characters plus following spaces at the start of any line
    text = re.sub(r"^#+\s*", "", text, flags=re.MULTILINE)
    # Remove ** and __
    text = text.replace("**", "").replace("__", "")
    # Remove single * and _ that wrap a word
    text = re.sub(r"(?<!\w)[*_](\S[^*_]*?)[*_](?!\w)", r"\1", text)
    
    # e. Collapse three or more consecutive newlines into exactly two ("\n\n"), and strip trailing spaces on each line
    lines = text.splitlines(keepends=True)
    processed_lines = []
    for line in lines:
        processed_lines.append(line.rstrip(" \r\n\t"))
    
    temp_text = "\n".join(processed_lines)
    text = re.sub(r"\n{3,}", "\n\n", temp_text)
    
    # f. Strip leading/trailing whitespace. If the result is empty, raise ReplyError("empty reply").
    text = text.strip()
    if not text:
        raise ReplyError("empty reply")
    
    # g. Length check and truncation
    if len(text) > max_chars:
        slice_text = text[:max_chars]
        # Find the last position in that slice where a sentence ends (a ".", "?" or "!" character)
        match = list(re.finditer(r"[.?!]", slice_text))
        if match:
            last_match = match[-1]
            # Cut just after it and strip
            text = slice_text[:last_match.end()].strip()
        else:
            # return result[:max_chars - 1] + "…" (U+2026)
            text = text[:max_chars - 1] + "…"
            
    return text

def count_questions(text: str) -> int:
    return len(re.findall(r"\?+", text))

def looks_like_tool_request(text: str) -> bool:
    # True if "<tool_call>" or "<function_call>" appears anywhere (case-insensitive)
    if re.search(r"<tool_call>|<function_call>", text, re.IGNORECASE):
        return True
    
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            if isinstance(data, dict):
                keys = {"tool", "tools", "tool_call", "function", "function_call", "action", "command"}
                if any(key in data for key in keys):
                    return True
        except (json.JSONDecodeError, ValueError):
            pass
            
    return False
