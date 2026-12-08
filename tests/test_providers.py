"""Remote provider adapters with a fake process runner: no real CLI or network is used."""
import json

import pytest

from app import providers as pv
from app.ollama_client import CancelToken

SCHEMA = {"type": "object"}
CID = "6a1f3c1e-0000-4000-8000-000000000001"


class FakeRunner:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def run(self, args, stdin_text, cwd, token, timeout, on_line=None):
        self.calls.append({"args": args, "stdin": stdin_text, "cwd": cwd, "timeout": timeout})
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        code, out, err = r
        if on_line:
            for line in out.splitlines():
                on_line(line)
        return code, out, err


def claude_ok(cid=CID, model="claude-sonnet-5-5", data=None):
    return 0, json.dumps({"type": "result", "is_error": False, "session_id": cid, "modelUsage": {model: {}},
                          "structured_output": data or {"reply": "Hi", "proposals": []}}), ""


def claude(runner):
    return pv.ClaudeAdapter(pv.spec("claude-sonnet-5-5"), runner=runner, exe="claude.exe")


def send(adapter, create=True, cid=CID, **kw):
    return adapter.send(conversation_id=cid, create=create, prompt="REQUEST", system="HEADER", schema=SCHEMA,
                        cwd="C:/work", token=CancelToken(), **kw)


def test_specs_cover_the_requested_targets():
    ids = [s.id for s in pv.SPECS]
    assert ids == ["claude-opus-5-5", "claude-sonnet-5-5", "codex-gpt-6.2-sol"]
    for s in pv.SPECS:
        assert s.effort == "medium"
    assert pv.spec("codex-gpt-6.2-sol").model == "gpt-6.2-sol"
    assert pv.spec("claude-opus-5-5").model == "claude-opus-5-5"
    assert pv.spec("nope") is None
    assert pv.spec("claude-sonnet-5-5").session_only_ok and not pv.spec("codex-gpt-6.2-sol").session_only_ok


def test_claude_create_locks_tools_and_uses_our_session_id():
    r = FakeRunner(claude_ok())
    res = send(claude(r))
    args = r.calls[0]["args"]
    assert args[:2] == ["claude.exe", "-p"]
    assert args[args.index("--model") + 1] == "claude-sonnet-5-5"
    assert args[args.index("--effort") + 1] == "medium"
    assert args[args.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in args and args[args.index("--setting-sources") + 1] == ""
    assert args[args.index("--session-id") + 1] == CID and "--resume" not in args
    assert args[args.index("--system-prompt") + 1] == "HEADER"
    assert json.loads(args[args.index("--json-schema") + 1]) == SCHEMA
    assert r.calls[0]["stdin"] == "REQUEST" and "REQUEST" not in " ".join(args)    # content never in argv
    assert res.data == {"reply": "Hi", "proposals": []} and res.conversation_id == CID


def test_claude_continue_resumes_the_same_conversation():
    r = FakeRunner(claude_ok())
    send(claude(r), create=False)
    args = r.calls[0]["args"]
    assert args[args.index("--resume") + 1] == CID and "--session-id" not in args


def test_claude_missing_conversation_is_a_continuation_error():
    r = FakeRunner((1, "", f"No conversation found with session ID: {CID}"))
    with pytest.raises(pv.ProviderError) as e:
        send(claude(r), create=False)
    assert e.value.code == "continuation"


def test_claude_existing_id_on_create_is_reported():
    r = FakeRunner((1, "", f"Error: Session ID {CID} is already in use."))
    with pytest.raises(pv.ProviderError) as e:
        send(claude(r))
    assert e.value.code == "exists"


def test_claude_other_model_answering_is_refused():
    r = FakeRunner(claude_ok(model="claude-haiku-5-5"))
    with pytest.raises(pv.ProviderError) as e:
        send(claude(r))
    assert e.value.code == "model_mismatch"


@pytest.mark.parametrize("out", ["not json", json.dumps({"is_error": False, "session_id": CID,
                                                        "modelUsage": {"claude-sonnet-5-5": {}}})])
def test_claude_without_structured_output_is_malformed(out):
    with pytest.raises(pv.ProviderError) as e:
        send(claude(FakeRunner((0, out, ""))))
    assert e.value.code == "malformed"


def test_timeout_after_start_leaves_status_unknown():
    with pytest.raises(pv.ProviderError) as e:
        send(claude(FakeRunner(pv.RunTimeout())))
    assert e.value.code == "unknown"


def codex_events(tid="th-1", text=None, extra=()):
    lines = [{"type": "thread.started", "thread_id": tid}, {"type": "turn.started"}, *extra,
             {"type": "item.completed", "item": {"type": "agent_message",
                                                  "text": text or json.dumps({"reply": "Hi", "proposals": []})}},
             {"type": "turn.completed"}]
    return 0, "\n".join(json.dumps(x) for x in lines), ""


def codex(runner, tmp_path):
    return pv.CodexAdapter(pv.spec("codex-gpt-6.2-sol"), runner=runner, exe="codex.exe",
                           schema_dir=str(tmp_path))


def test_codex_create_disables_tools_and_reports_thread(tmp_path):
    seen = []
    r = FakeRunner(codex_events())
    res = codex(r, tmp_path).send(conversation_id=None, create=True, prompt="REQUEST", system="HEADER",
                                 schema=SCHEMA, cwd="C:/work", token=CancelToken(), on_conversation=seen.append)
    args = r.calls[0]["args"]
    assert args[:3] == ["codex.exe", "exec", "--json"]
    assert args[args.index("-m") + 1] == "gpt-6.2-sol"
    assert 'model_reasoning_effort="medium"' in args and 'web_search="disabled"' in args
    for feature in ("shell_tool", "apps", "plugins", "browser_use", "computer_use", "hooks"):
        assert feature in args
    assert "--ignore-user-config" in args and "--ignore-rules" in args
    assert args[args.index("--sandbox") + 1] == "read-only" and args[args.index("-C") + 1] == "C:/work"
    assert json.load(open(args[args.index("--output-schema") + 1])) == SCHEMA
    assert args[-1] == "-" and r.calls[0]["stdin"].startswith("HEADER") and "REQUEST" in r.calls[0]["stdin"]
    assert seen == ["th-1"] and res.conversation_id == "th-1" and res.data["reply"] == "Hi"


def test_codex_continue_uses_exec_resume(tmp_path):
    r = FakeRunner(codex_events())
    codex(r, tmp_path).send(conversation_id="th-1", create=False, prompt="P", system="H", schema=SCHEMA,
                            cwd="C:/work", token=CancelToken())
    args = r.calls[0]["args"]
    assert args[1:5] == ["exec", "resume", "th-1", "--json"]


def test_codex_resume_into_another_thread_is_refused(tmp_path):
    r = FakeRunner(codex_events(tid="th-OTHER"))
    with pytest.raises(pv.ProviderError) as e:
        codex(r, tmp_path).send(conversation_id="th-1", create=False, prompt="P", system="H", schema=SCHEMA,
                                cwd="C:/work", token=CancelToken())
    assert e.value.code == "continuation"


def test_codex_tool_use_is_refused(tmp_path):
    r = FakeRunner(codex_events(extra=[{"type": "item.completed", "item": {"type": "command_execution"}}]))
    with pytest.raises(pv.ProviderError) as e:
        codex(r, tmp_path).send(conversation_id=None, create=True, prompt="P", system="H", schema=SCHEMA,
                                cwd="C:/work", token=CancelToken())
    assert e.value.code == "tool_use"


def test_codex_failed_turn(tmp_path):
    out = "\n".join(json.dumps(x) for x in [{"type": "thread.started", "thread_id": "th-1"},
                                            {"type": "turn.failed", "error": {"message": "quota exceeded"}}])
    with pytest.raises(pv.ProviderError) as e:
        codex(FakeRunner((1, out, "")), tmp_path).send(conversation_id=None, create=True, prompt="P", system="H",
                                                       schema=SCHEMA, cwd="C:/w", token=CancelToken())
    assert e.value.code == "failed" and "quota" in str(e.value)


def test_codex_model_check_reads_the_client_cache(tmp_path):
    cache = tmp_path / "models_cache.json"
    cache.write_text(json.dumps({"models": [{"slug": "gpt-6.2-sol", "supported_reasoning_levels": [
        {"effort": "low"}, {"effort": "medium"}]}]}))
    assert pv.codex_model_supported(str(cache), "gpt-6.2-sol", "medium") == (True, "")
    ok, why = pv.codex_model_supported(str(cache), "gpt-6.2-sol", "ultra")
    assert not ok and "ultra" in why
    ok, why = pv.codex_model_supported(str(cache), "gpt-9", "medium")
    assert not ok and "gpt-9" in why
    ok, why = pv.codex_model_supported(str(tmp_path / "missing.json"), "gpt-6.2-sol", "medium")
    assert not ok


def test_check_reports_missing_client():
    a = pv.ClaudeAdapter(pv.spec("claude-opus-5-5"), runner=FakeRunner(), exe=None)
    av = a.check()
    assert not av.ok and "Claude Code" in av.reason


# ---------------------------------------------------------------- yapping: plain text, web search allowed

def test_claude_plain_turn_allows_only_web_search_and_returns_text():
    out = json.dumps({"type": "result", "is_error": False, "session_id": CID,
                      "modelUsage": {"claude-sonnet-5-5": {}}, "result": "Plain answer."})
    r = FakeRunner((0, out, ""))
    res = claude(r).send(conversation_id=CID, create=True, prompt="Just my message", system="", schema=None,
                        cwd="C:/work", token=CancelToken(), web_search=True)
    args = r.calls[0]["args"]
    assert args[args.index("--tools") + 1] == "WebSearch" and args[args.index("--allowedTools") + 1] == "WebSearch"
    assert "--json-schema" not in args and "--strict-mcp-config" in args
    assert args[args.index("--system-prompt") + 1] == pv.CLAUDE_PLAIN_SYSTEM
    assert res.data == {"answer": "Plain answer."}


def test_claude_plain_turn_with_empty_answer_is_malformed():
    out = json.dumps({"type": "result", "is_error": False, "session_id": CID,
                      "modelUsage": {"claude-sonnet-5-5": {}}, "result": "  "})
    with pytest.raises(pv.ProviderError) as e:
        claude(FakeRunner((0, out, ""))).send(conversation_id=CID, create=True, prompt="P", system="", schema=None,
                                              cwd="C:/work", token=CancelToken(), web_search=True)
    assert e.value.code == "malformed"


def test_codex_plain_turn_searches_live_and_sends_only_the_message(tmp_path):
    search = {"type": "item.completed", "item": {"type": "web_search", "query": "feminist waves"}}
    r = FakeRunner(codex_events(text="Plain answer.", extra=(search,)))
    res = codex(r, tmp_path).send(conversation_id=None, create=True, prompt="Just my message", system="",
                                  schema=None, cwd="C:/work", token=CancelToken(), web_search=True)
    args = r.calls[0]["args"]
    assert 'web_search="live"' in args and 'web_search="disabled"' not in args
    assert "--output-schema" not in args and "shell_tool" in args
    assert r.calls[0]["stdin"] == "Just my message"
    assert res.data == {"answer": "Plain answer."}


def test_codex_web_search_item_is_refused_without_web_search(tmp_path):
    search = {"type": "item.completed", "item": {"type": "web_search", "query": "x"}}
    with pytest.raises(pv.ProviderError) as e:
        codex(FakeRunner(codex_events(extra=(search,))), tmp_path).send(
            conversation_id=None, create=True, prompt="P", system="H", schema=SCHEMA, cwd="C:/work",
            token=CancelToken())
    assert e.value.code == "tool_use"
