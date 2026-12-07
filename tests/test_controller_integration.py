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


def commit_json(**kw):
    base = {"summary": "You talked about opening the practice sheet.\n\nYou noticed that starting small helped.",
            "contexts": [], "goals": []}
    return json.dumps(base | kw)


def study_world(ctl):
    study = ctl.create_context("Study", "Second year.")
    gid = ctl.add_goal("Practice twice a week", [study], milestones=[{"title": "Open the practice sheet"}])
    ctl.select_context(study)
    ctl.set_settings(feeling=Feeling.READY)
    return study, gid


def test_end_session_commits_summary_contexts_and_goals(env):
    ctl, runner, events = env
    study, gid = study_world(ctl)
    ctl.send("I opened the practice sheet and did the first question.")
    settle(ctl)
    runner.replies = [commit_json(contexts=[{"context": "C1", "text": "Starting with one question works for me."}],
                                  goals=[{"goal": "G1", "note": "Did the first question.", "met": ["M1"]}])]
    ctl.end_session()
    settle(ctl)
    sid = ctl.current.id
    assert events[-1].kind == "review_ready" and events[-1].data["committed"] is True
    request = runner.calls[-1]
    assert request["num_predict"] == 2000 and "User: I opened the practice sheet" in request["messages"][1]["content"]
    s = ctl.session(sid)
    assert s["state"] == "reviewed" and s["summary"].startswith("You talked about opening")
    assert ctl.context(study)["body"].endswith(": Starting with one question works for me.")
    assert [e["note"] for e in ctl.progress(gid)] == ["Did the first question."]
    assert ctl.goal_progress(gid)["all_met"]
    rec = ctl.last_commit(sid)["record"]
    assert [c["name"] for c in rec["contexts"]] == ["Study"] and len(rec["milestones"]) == 1
    # Undo puts contexts and goals back; the summary stays
    ctl.undo_commit(sid)
    assert ctl.context(study)["body"] == "Second year." and ctl.progress(gid) == []
    assert not ctl.goal_progress(gid)["all_met"] and ctl.session(sid)["summary"]


def test_continuing_and_ending_again_covers_only_new_turns(env):
    ctl, runner, _ = env
    study, _ = study_world(ctl)
    ctl.send("First topic: the practice sheet.")
    settle(ctl)
    runner.replies = [commit_json(summary="Part one.")]
    ctl.end_session()
    settle(ctl)
    sid = ctl.current.id
    ctl.continue_session(sid)
    ctl.send("Second topic: sleep.")
    settle(ctl)
    runner.replies = [commit_json(summary="Part two.")]
    ctl.end_session()
    settle(ctl)
    sent = runner.calls[-1]["messages"][1]["content"]
    assert "Second topic" in sent and "First topic" not in sent
    assert ctl.session(sid)["summary"] == "Part one.\n\nPart two."


def test_return_to_chat_while_the_summary_is_written(env):
    ctl, runner, _ = env
    study, _ = study_world(ctl)
    ctl.write_journal("A note")
    runner.block = threading.Event()
    rev = ctl.end_session()
    sid = ctl.current.id
    ctl.return_to_chat(sid)
    runner.block.set()
    settle(ctl)
    s = ctl.session(sid)
    assert s["state"] == "open" and s["revision"] == rev + 1 and ctl.last_commit(sid) is None
    assert ctl.context(study)["version"] == 1


def test_session_only_chat_asks_once_before_writing_to_this_device(env, tmp_path):
    ctl, runner, events = env
    study = ctl.create_context("Study", "Second year.")
    ctl.new_session("session_only")
    ctl.select_context(study)
    ctl.set_settings(feeling=Feeling.TIRED)
    ctl.send("Short walks help me reset before studying.")
    settle(ctl)
    sid = ctl.current.id
    runner.replies = [commit_json(contexts=[{"context": "C1", "text": "Short walks help me reset."}])]
    ctl.end_session()
    settle(ctl)
    assert events[-1].data["committed"] is False
    assert ctl.pending_commit(sid).contexts[0]["text"] == "Short walks help me reset."
    assert ctl.context(study)["version"] == 1                       # nothing written yet
    ctl.save_pending_commit(sid)
    assert ctl.context(study)["body"].endswith("Short walks help me reset.")
    on_disk = db.connect(str(tmp_path / "reflection.db"))
    assert on_disk.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert on_disk.execute("SELECT COUNT(*) FROM turns").fetchone()[0] == 0
    on_disk.close()


def test_failed_summary_then_write_it_myself_or_end_without(env):
    ctl, runner, events = env
    study, _ = study_world(ctl)
    ctl.write_journal("A note")
    runner.replies = [ModelError("unavailable")]
    ctl.end_session()
    settle(ctl)
    sid = ctl.current.id
    assert events[-1].kind == "review_failed" and events[-1].data["code"] == "unavailable"
    assert ctl.session(sid)["state"] == "ended"
    ctl.write_summary_myself(sid, "I wrote this myself.")
    assert ctl.session(sid)["summary"] == "I wrote this myself." and ctl.context(study)["version"] == 1
    ctl.continue_session(sid)
    ctl.write_journal("Another note")
    runner.replies = ["not json"]
    ctl.end_session()
    settle(ctl)
    assert events[-1].data["code"] == "malformed"
    ctl.close_without_summary(sid)
    assert ctl.session(sid)["state"] == "reviewed" and ctl.session(sid)["summary"] == "I wrote this myself."


def test_session_with_nothing_new_commits_without_a_model_call(env):
    ctl, runner, _ = env
    study_world(ctl)
    ctl.write_journal("A note")
    runner.replies = [commit_json()]
    ctl.end_session()
    settle(ctl)
    sid = ctl.current.id
    ctl.continue_session(sid)
    calls = len(runner.calls)
    ctl.end_session()
    settle(ctl)
    assert len(runner.calls) == calls and ctl.session(sid)["state"] == "reviewed"


def test_delete_chat_removes_its_goal_notes_or_keeps_them(env):
    ctl, runner, _ = env
    study, gid = study_world(ctl)
    for keep in (False, True):
        ctl.new_session()
        ctl.select_context(study)
        ctl.set_settings(feeling=Feeling.READY)
        ctl.write_journal("Writing first thing helps.")
        runner.replies = [commit_json(goals=[{"goal": "G1", "note": f"Wrote first {keep}", "met": []}])]
        ctl.end_session()
        settle(ctl)
        sid = ctl.current.id
        assert len(ctl.deletion_preview(sid)["derived_only"]) == 1
        ctl.delete_session(sid, keep_derived=keep)
        assert ctl.session(sid) is None
    assert [e["note"] for e in ctl.progress(gid)] == ["Wrote first True"]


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
