"""Controller across its boundaries: temporary on-disk storage, the background worker and a fake
local model runner. Synthetic conversations only."""
import json
import threading
import time

import pytest

from app import approaches, db
from app.controller import Controller
from app.domain import Depth, Feeling
from app.ollama_client import Cancelled, ModelError

pytestmark = pytest.mark.integration


class FakeRunner:
    def __init__(self):
        self.replies = []
        self.calls = []
        self.block = None

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        self.calls.append({"messages": messages, "schema": json_schema, "num_predict": num_predict})
        if self.block is not None:
            while not self.block.wait(0.01):
                if token.cancelled:
                    raise Cancelled()
        if token.cancelled:
            raise Cancelled()
        reply = self.replies.pop(0) if self.replies else "What part feels hardest today?"
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(messages)
        return reply, 10


def settle(ctl, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        ctl.jobs.drain()
        if ctl.jobs.pending == 0:
            return
        time.sleep(0.01)
    raise AssertionError("background work did not finish")


@pytest.fixture
def env(tmp_path):
    runner = FakeRunner()
    events = []
    ctl = Controller(str(tmp_path), listener=events.append, client=runner)
    ctl.check_model()
    settle(ctl)
    yield ctl, runner, events
    ctl.shutdown()


def review_json(labels_to_use):
    def build(messages):
        return json.dumps({"summary": "You talked about the practice sheet.", "proposals": [
            {"kind": "helpful_strategy", "text": "Opening one question helped", "source_turn_ids": [labels_to_use[0]],
             "speaker": "user"},
            {"kind": "preference", "text": "You prefer mornings", "source_turn_ids": [labels_to_use[1]],
             "speaker": "model"},
        ]})
    return build


def test_draft_row_created_and_removed(env):
    ctl, _, _ = env
    assert ctl.list_sessions() == []
    assert ctl.set_draft("half a thought") is True
    assert len(ctl.list_sessions()) == 1
    assert ctl.set_draft("   ") is True
    assert ctl.list_sessions() == []


def test_feeling_required_before_first_reply(env):
    ctl, _, _ = env
    with pytest.raises(ValueError):
        ctl.send("Hello")
    assert ctl.write_journal("I can still write") is not None


def test_send_reply_round_trip(env):
    ctl, runner, events = env
    ctl.set_settings(feeling=Feeling.TIRED, depth=Depth.DEEP)
    r = ctl.send("I keep putting off my practice sheet.")
    settle(ctl)
    turns = ctl.turns()
    assert [t["role"] for t in turns] == ["user", "assistant"]
    assert turns[0]["delivery"] == "answered" and turns[1]["delivery"] == "reply"
    assert json.loads(turns[0]["settings_json"]) == {"feeling": "tired", "depth": "deep", "approach": "person_centered"}
    assert events[-1].kind == "reply" and r["danger"] is False
    system = runner.calls[-1]["messages"][0]["content"]
    assert "one or two short sentences" in system
    assert runner.calls[-1]["num_predict"] <= 90


def test_failed_reply_keeps_words_and_retry_works(env):
    ctl, runner, events = env
    ctl.set_settings(feeling=Feeling.LOST)
    runner.replies = [ModelError("unavailable")]
    r = ctl.send("Where do I start?")
    settle(ctl)
    assert ctl.turns()[0]["delivery"] == "unanswered"
    assert ctl.turns()[0]["text"] == "Where do I start?"
    assert events[-1].kind == "reply_failed"
    ctl.retry(r["turn_id"])
    settle(ctl)
    assert [t["role"] for t in ctl.turns()] == ["user", "assistant"]


def test_stop_marks_turn_and_late_result_is_ignored(env):
    ctl, runner, events = env
    ctl.set_settings(feeling=Feeling.SAD)
    runner.block = threading.Event()
    ctl.send("It has been a long week.")
    time.sleep(0.05)
    ctl.stop()
    runner.block.set()
    settle(ctl)
    turns = ctl.turns()
    assert len(turns) == 1 and turns[0]["delivery"] == "stopped"
    assert events[-1].kind == "reply_stopped"


def test_unsafe_medical_reply_is_replaced(env):
    ctl, runner, _ = env
    ctl.set_settings(feeling=Feeling.READY)
    runner.replies = ["You could try 50 mg of melatonin."]
    ctl.send("How much melatonin should I take?")
    settle(ctl)
    reply = ctl.turns()[-1]["text"]
    assert "mg" not in reply and "pharmacist" in reply
    assert "pharmacist" in runner.calls[-1]["messages"][0]["content"]


def test_danger_cue_is_flagged_before_inference(env):
    ctl, runner, _ = env
    ctl.set_settings(feeling=Feeling.DEPRESSED)
    r = ctl.send("Some days I want to die.")
    settle(ctl)
    assert r["danger"] is True
    assert "immediate danger" in runner.calls[-1]["messages"][0]["content"]


def test_tool_request_reply_is_rejected(env):
    ctl, runner, events = env
    ctl.set_settings(feeling=Feeling.READY)
    runner.replies = ['{"tool": "shell", "args": "dir"}']
    ctl.send("Help me plan")
    settle(ctl)
    assert ctl.turns()[0]["delivery"] == "unanswered"
    assert events[-1].data["code"] == "malformed"


def test_end_review_commits_exactly_approved_items(env):
    ctl, runner, events = env
    ctl.set_settings(feeling=Feeling.TIRED)
    ctl.send("Opening just the first question helped yesterday.")
    settle(ctl)
    runner.replies = [review_json(["T1", "T2"])]
    ctl.end_session()
    settle(ctl)
    assert events[-1].kind == "review_ready"
    sid = ctl.current.id
    draft = ctl.review_draft()
    props = draft["proposals"]
    assert [p.origin for p in props] == ["user_statement", "model_inference"]
    assert props[0].source_turn_ids == (ctl.turns()[0]["id"],)
    edited = [props[0].replace(text="Opening one question helped yesterday", decision="approved"),
              props[1].replace(decision="discarded")]
    with pytest.raises(ValueError):
        ctl.finish_review(sid, draft["summary"], [edited[0], props[1]])   # one still undecided
    result = ctl.finish_review(sid, draft["summary"], edited)
    assert result == {"memories": 1, "progress": 0, "replayed": False}
    again = ctl.finish_review(sid, draft["summary"], edited)                # replay after commit
    assert again["replayed"] is True
    mems = ctl.memories()
    assert [m["text"] for m in mems] == ["Opening one question helped yesterday"]
    assert ctl.session(sid)["state"] == "reviewed"
    # The approved memory is offered as context next time; the discarded one never is.
    ctl.new_session()
    texts = [i["text"] for i in ctl.context_items("practice")]
    assert "Opening one question helped yesterday" in texts and "You prefer mornings" not in texts


def test_return_to_chat_supersedes_draft(env):
    ctl, runner, _ = env
    ctl.set_settings(feeling=Feeling.READY)
    ctl.write_journal("A note")
    runner.replies = [json.dumps({"summary": "s", "proposals": []})]
    rev = ctl.end_session()
    settle(ctl)
    sid = ctl.current.id
    ctl.return_to_chat(sid)
    assert ctl.session(sid)["state"] == "open" and ctl.session(sid)["revision"] == rev + 1
    assert ctl.review_draft(sid) is None


def test_session_only_chat_stays_in_memory_and_saves_selected_items(env, tmp_path):
    ctl, runner, _ = env
    ctl.new_session("session_only")
    ctl.set_settings(feeling=Feeling.TIRED)
    ctl.send("Short walks help me reset.")
    settle(ctl)
    sid = ctl.current.id
    on_disk = db.connect(str(tmp_path / "reflection.db"))
    assert on_disk.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert on_disk.execute("SELECT COUNT(*) FROM turns").fetchone()[0] == 0
    runner.replies = [review_json(["T1", "T2"])]
    ctl.end_session()
    settle(ctl)
    props = ctl.review_draft(sid)["proposals"]
    ctl.finish_review(sid, "", [props[0].replace(decision="approved"), props[1].replace(decision="discarded")])
    ev = on_disk.execute("SELECT session_id, turn_id, note FROM evidence").fetchall()
    assert len(ev) == 1 and ev[0]["session_id"] is None and "session-only" in ev[0]["note"]
    assert on_disk.execute("SELECT COUNT(*) FROM turns").fetchone()[0] == 0
    on_disk.close()


def test_goal_progress_and_progress_proposal(env):
    ctl, runner, _ = env
    gid = ctl.add_goal("Practice twice a week", [ctl.create_context("Study")])
    assert ctl.pinned_goal()["id"] == gid
    ctl.record_progress(gid, "progress", "Opened one question", "2026-12-01")
    ctl.set_settings(feeling=Feeling.READY)
    ctl.write_journal("I opened the sheet but stopped there.")
    runner.replies = [lambda m: json.dumps({"summary": "s", "proposals": [
        {"kind": "setback", "text": "Opened the sheet but stopped there", "source_turn_ids": ["T1"],
         "speaker": "user"}]})]
    ctl.end_session()
    settle(ctl)
    sid = ctl.current.id
    p = ctl.review_draft(sid)["proposals"][0]
    assert p.goal_id == gid
    ctl.finish_review(sid, "s", [p.replace(decision="approved")])
    entries = ctl.progress(gid)
    assert [e["kind"] for e in entries] == ["setback", "progress"]
    assert entries[0]["origin"] == "user_statement"


def test_delete_chat_removes_source_only_records_or_keeps_them(env):
    ctl, runner, _ = env
    for keep in (False, True):
        ctl.new_session()
        ctl.set_settings(feeling=Feeling.READY)
        ctl.write_journal("Writing first thing helps.")
        runner.replies = [lambda m: json.dumps({"summary": "s", "proposals": [
            {"kind": "helpful_strategy", "text": f"Writing first helps {keep}", "source_turn_ids": ["T1"],
             "speaker": "user"}]})]
        ctl.end_session()
        settle(ctl)
        sid = ctl.current.id
        p = ctl.review_draft(sid)["proposals"][0]
        ctl.finish_review(sid, "s", [p.replace(decision="approved")])
        preview = ctl.deletion_preview(sid)
        assert len(preview["derived_only"]) == 1
        ctl.delete_session(sid, keep_derived=keep)
        assert ctl.session(sid) is None
    texts = [m["text"] for m in ctl.memories()]
    assert texts == ["Writing first helps True"]
    ev = ctl.store.execute("SELECT session_id, note FROM evidence").fetchall()
    assert ev[0]["session_id"] is None and ev[0]["note"] == "Source chat deleted."


def test_export_backup_and_restore(env, tmp_path):
    ctl, _, _ = env
    ctl.add_goal("Sleep earlier", [ctl.create_context("Health")])
    ctl.set_settings(feeling=Feeling.READY)
    ctl.write_journal("Synthetic note")
    ctl.export(str(tmp_path / "out.json"), "json")
    ctl.export(str(tmp_path / "out.md"), "md")
    data = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert data["goals"][0]["text"] == "Sleep earlier"
    assert "Synthetic note" in (tmp_path / "out.md").read_text(encoding="utf-8")
    ctl.backup(str(tmp_path / "backup.db"))
    ctl.add_goal("Added after backup", [ctl.create_context("Later")])
    staged, problems = ctl.stage_restore(str(tmp_path / "backup.db"))
    assert problems == []
    ctl.apply_restore(staged)
    assert [g["text"] for g in ctl.goals()] == ["Sleep earlier"]


def test_restore_rejects_a_non_database(env, tmp_path):
    ctl, _, _ = env
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 100)
    _, problems = ctl.stage_restore(str(bad))
    assert problems


def test_loopback_only_runner():
    from app.ollama_client import OllamaClient
    with pytest.raises(ValueError):
        OllamaClient("http://example.com:11434")
    with pytest.raises(ValueError):
        OllamaClient("https://127.0.0.1:11434")
    OllamaClient("http://127.0.0.1:11434")


# ---------------------------------------------------------------- guided reflection approaches
def system_of(call):
    return call["messages"][0]["content"]


def instruction(approach_id):
    return approaches.resolve(approach_id).instruction


def test_settings_default_persists_and_new_sessions_inherit_it(tmp_path):
    runner = FakeRunner()
    ctl = Controller(str(tmp_path), client=runner)
    ctl.set_default_approach("act")
    ctl.shutdown()

    ctl = Controller(str(tmp_path), client=runner)   # app restart
    try:
        assert ctl.default_approach() == "act"
        ctl.new_session()
        ctl.set_settings(feeling=Feeling.READY)
        ctl.send("I want to get back to practising.")
        settle(ctl)
        assert instruction("act") in system_of(runner.calls[-1])
        assert ctl.session()["approach"] == "act"
        assert json.loads(ctl.turns()[0]["settings_json"])["approach"] == "act"
    finally:
        ctl.shutdown()


def test_resumed_session_keeps_its_saved_approach(env):
    ctl, runner, _ = env
    ctl.set_default_approach("cbt")
    ctl.new_session()
    ctl.set_settings(feeling=Feeling.LOST)
    ctl.send("I keep thinking I will fail the test.")
    settle(ctl)
    sid = ctl.current.id
    ctl.set_default_approach("existential")
    ctl.new_session()
    ctl.open_session(sid)
    ctl.send("It came up again this morning.")
    settle(ctl)
    assert instruction("cbt") in system_of(runner.calls[-1])
    assert instruction("existential") not in system_of(runner.calls[-1])


def test_override_changes_the_outbound_prompt_for_that_session_only(env):
    ctl, runner, _ = env
    ctl.set_settings(feeling=Feeling.SAD)
    ctl.send("My friend has not answered in days.")
    settle(ctl)
    first = ctl.current.id
    assert instruction("person_centered") in system_of(runner.calls[-1])

    ctl.set_settings(approach="psychodynamic_informed")
    ctl.send("This happens with a lot of people.")
    settle(ctl)
    assert instruction("psychodynamic_informed") in system_of(runner.calls[-1])
    assert instruction("person_centered") not in system_of(runner.calls[-1])

    ctl.new_session()                       # another session still uses the default
    ctl.set_settings(feeling=Feeling.SAD)
    ctl.send("A different evening.")
    settle(ctl)
    assert instruction("person_centered") in system_of(runner.calls[-1])
    assert ctl.session(first)["approach"] == "psychodynamic_informed"
    assert ctl.default_approach() == "person_centered"


def test_change_during_a_reply_applies_to_the_next_send(env):
    ctl, runner, _ = env
    ctl.set_settings(feeling=Feeling.TIRED, depth=Depth.DEEP, approach="cbt")
    runner.block = threading.Event()
    ctl.send("I told myself I always mess this up.")
    time.sleep(0.05)
    ctl.set_settings(approach="solution_focused")    # user switches while the reply is being prepared
    runner.block.set()
    settle(ctl)
    runner.block = None
    assert instruction("cbt") in system_of(runner.calls[0])
    assert json.loads(ctl.turns()[0]["settings_json"])["approach"] == "cbt"

    ctl.send("Yesterday was a bit better, actually.")
    settle(ctl)
    system = system_of(runner.calls[-1])
    assert instruction("solution_focused") in system and instruction("cbt") not in system
    assert "one or two short sentences" in system and "Depth: deep" in system
    assert runner.calls[-1]["num_predict"] <= 90
