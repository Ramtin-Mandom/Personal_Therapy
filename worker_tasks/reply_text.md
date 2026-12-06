Write the Python module `app/reply_text.py` (standard library only: re, json). It cleans a model reply before
the app shows it as plain text.

1. `class ReplyError(ValueError)`: raised when a reply has no usable text.

2. `sanitize_reply(text: str, max_chars: int) -> str`, applying these steps in order:
   a. Remove every `<think>...</think>` block (non-greedy, across newlines, case-insensitive).
   b. Replace "\r\n" and "\r" with "\n".
   c. Remove control characters: every character with code < 32 except "\n" and "\t", and code 127.
   d. Remove markdown: at the start of any line remove leading "#" characters plus following spaces
      (regex `^#+\s*` with re.MULTILINE); remove `**` and `__`; then remove single `*` and `_` that wrap a
      word, using `re.sub(r"(?<!\w)[*_](\S[^*_]*?)[*_](?!\w)", r"\1", text)`.
   e. Collapse three or more consecutive newlines into exactly two ("\n\n"), and strip trailing spaces on
      each line.
   f. Strip leading/trailing whitespace. If the result is empty, raise ReplyError("empty reply").
   g. If len(result) > max_chars: take result[:max_chars]; find the last position in that slice where a
      sentence ends (a ".", "?" or "!" character); if there is one, cut just after it and strip; otherwise
      return result[:max_chars - 1] + "…" (U+2026).
   Return the result.

3. `count_questions(text: str) -> int`: the number of runs of consecutive "?" characters
   (`len(re.findall(r"\?+", text))`).

4. `looks_like_tool_request(text: str) -> bool`
   - True if "<tool_call>" or "<function_call>" appears anywhere (case-insensitive).
   - Otherwise, if the stripped text starts with "{": try json.loads; if it parses to a dict that has any of
     the keys "tool", "tools", "tool_call", "function", "function_call", "action", "command", return True.
   - Otherwise (including JSON errors) return False.
