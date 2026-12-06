import pytest

from app.reply_text import ReplyError, count_questions, looks_like_tool_request, sanitize_reply


def test_sanitize_strips_and_keeps_plain_text():
    assert sanitize_reply("  It sounds tiring.  ", 500) == "It sounds tiring."


def test_sanitize_removes_think_block():
    raw = "<think>internal notes\nmore</think>\nWhat part feels hardest?"
    assert sanitize_reply(raw, 500) == "What part feels hardest?"


def test_sanitize_removes_control_characters_but_keeps_newlines():
    assert sanitize_reply("One\x00 two\x07\nthree\tfour", 500) == "One two\nthree\tfour"


def test_sanitize_collapses_blank_lines_and_normalises_newlines():
    assert sanitize_reply("First.\r\n\r\n\r\n\r\nSecond.", 500) == "First.\n\nSecond."


def test_sanitize_removes_markdown_emphasis_and_headings():
    assert sanitize_reply("## Note\n**It** sounds *hard*.", 500) == "Note\nIt sounds hard."


def test_sanitize_truncates_at_sentence_boundary():
    text = "First sentence here. Second sentence is longer than the limit allows."
    assert sanitize_reply(text, 30) == "First sentence here."


def test_sanitize_truncates_question_boundary():
    text = "Is it heavy? I wonder whether it might help to talk about the other part of it."
    assert sanitize_reply(text, 40) == "Is it heavy?"


def test_sanitize_hard_cut_when_no_boundary():
    assert sanitize_reply("abcdefghijklmnopqrstuvwxyz", 10) == "abcdefghi…"


def test_sanitize_empty_raises():
    with pytest.raises(ReplyError):
        sanitize_reply("   ", 100)
    with pytest.raises(ReplyError):
        sanitize_reply("<think>only thinking</think>", 100)


def test_count_questions():
    assert count_questions("How are you? What helps?") == 2
    assert count_questions("No questions here.") == 0
    assert count_questions("Really?? Okay.") == 1


def test_looks_like_tool_request():
    assert looks_like_tool_request('{"tool": "shell", "args": "dir"}')
    assert looks_like_tool_request('  {"function_call": {"name": "x"}}')
    assert looks_like_tool_request('{"action": "delete"}')
    assert looks_like_tool_request("Sure. <tool_call>run</tool_call>")
    assert not looks_like_tool_request("What would help you take one small action?")
    assert not looks_like_tool_request('{"summary": "fine"}')
    assert not looks_like_tool_request("{not json")
