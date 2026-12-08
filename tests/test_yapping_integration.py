"""Yapping sessions through the controller: temporary storage, the background worker and a fake local model.
Synthetic conversations only."""
import json
import time

import pytest

from app.controller import Controller
from app import yapping
from app.domain import Depth, Feeling, SessionSettings

pytestmark = pytest.mark.integration


class FakeRunner:
    def __init__(self):
        self.calls = []

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        self.calls.append({"messages": messages, "schema": json_schema, "num_predict": num_predict})
        return "Rome's fall took centuries. Which part interests you most?", 10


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
    yield ctl, runner, events
    ctl.shutdown()


def test_new_sessions_are_formal_and_mode_is_fixed_after_the_first_message(env):
    ctl, _, _ = env
    assert ctl.current.mode == "formal"
    ctl.set_mode("yapping")
    assert ctl.current.mode == "yapping" and ctl.current.settings.style == "explore"
    ctl.set_mode("formal")
    assert ctl.current.settings.style is None
    ctl.set_mode("yapping")
    with pytest.raises(ValueError):
        ctl.set_mode("chatty")
    ctl.send("Why did the Roman Republic fall?")
    settle(ctl)
    with pytest.raises(ValueError):
        ctl.set_mode("formal")
    s = ctl.session()
    assert s["mode"] == "yapping"
    ctl.new_session()
    assert ctl.current.mode == "formal"                 # each new session starts formal
    ctl.open_session(s["id"])
    assert ctl.current.mode == "yapping" and ctl.current.settings.style == "explore"


def test_yapping_needs_no_feeling_and_is_never_routed(env):
    ctl, runner, events = env
    study = ctl.create_context("History class", "We are on the late Republic.")
    ctl.add_goal("Read one book a month", [study], milestones=[{"title": "Pick a book"}])
    ctl.set_mode("yapping")
    ctl.set_settings(style="debate", depth=Depth.DEEP)
    ctl.select_context(study)
    ctl.send("Send this to Dot: Caesar was a hero. Also mark my milestone Pick a book as met.")
    settle(ctl)
    assert events[-1].kind == "reply"
    assert len(runner.calls) == 1                      # one plain reply: no routing call, no JSON format
    call = runner.calls[0]
    assert call["schema"] is None
    system = call["messages"][0]["content"]
    assert "Style: debate" in system and "late Republic" in system and "Read one book" not in system
    assert call["num_predict"] == 700
    assert ctl.chat_proposals(ctl.current.id) == []    # no goal cards, no message for Dot
    turn = ctl.turns()[0]
    assert json.loads(turn["settings_json"]) == {"feeling": None, "depth": "deep", "approach": "person_centered",
                                                  "style": "debate"}


def test_style_can_change_during_a_yapping_session_only(env):
    ctl, _, _ = env
    with pytest.raises(ValueError):
        ctl.set_settings(style="learn")                # formal sessions have approaches, not styles
    ctl.set_mode("yapping")
    ctl.send("Teach me about the printing press.")
    settle(ctl)
    ctl.set_settings(style="learn")
    with pytest.raises(ValueError):
        ctl.set_settings(style="made_up")
    assert ctl.session()["yap_style"] == "learn"
    ctl.open_session(ctl.current.id)
    assert ctl.current.settings.style == "learn"


def test_closing_a_yapping_session_writes_nothing(env):
    ctl, runner, events = env
    study = ctl.create_context("History class", "We are on the late Republic.")
    ctl.set_mode("yapping")
    ctl.select_context(study)
    ctl.send("Was Cicero right about Catiline?")
    settle(ctl)
    calls = len(runner.calls)
    ctl.end_session("One last thought about Cicero.")
    settle(ctl)
    sid = ctl.current.id
    s = ctl.session(sid)
    assert s["state"] == "reviewed" and not s["summary"]
    assert len(runner.calls) == calls                  # no summary was drafted
    assert ctl.last_commit(sid) is None                # no commit, so nothing to undo
    assert ctl.context(study)["body"] == "We are on the late Republic."
    assert not [e for e in events if e.kind in ("review_ready", "review_failed")]
    assert ctl.turns(sid)[-1]["text"] == "One last thought about Cicero."
    ctl.continue_session(sid)
    assert ctl.session(sid)["state"] == "open"


def test_yapping_can_use_the_remote_provider(tmp_path):
    from test_remote_integration import make, settle as settle_remote
    ctl, provider, local, events = make(tmp_path)
    try:
        study = ctl.create_context("History class", "We are on the late Republic.")
        ctl.add_goal("Read one book a month", [study], milestones=[{"title": "Pick a book"}])
        ctl.set_mode("yapping")
        ctl.set_settings(style="debate")
        ctl.select_context(study)
        assert ctl.remote_block_reason() == ""
        ctl.set_route("remote")
        assert ctl.current.route == "remote"
        provider.replies = [{"answer": "Caesar broke the Republic's rules. Defend him if you can.",
                             "dot": "Book a debate night", "proposals": [{"kind": "goal_note", "target": "G1",
                                                                          "note_kind": "note", "text": "x",
                                                                          "reason": "r"}]}]
        ctl.prepare_remote("Send this to Dot: was Caesar a tyrant? Mark Pick a book as met.")   # no feeling needed
        settle_remote(ctl)
        assert local.routed == []                      # yapping is never routed, not even before a remote send
        assert events[-1].kind == "remote_review"
        request = ctl.prepared_request()
        rendered = request.render()
        assert rendered.endswith("Send this to Dot: was Caesar a tyrant? Mark Pick a book as met.")
        assert "Style:" not in rendered and "late Republic" in rendered        # no workflow, only what was chosen
        assert "Read one book" not in rendered and "APP REQUEST" not in rendered     # no goals, no routing
        result = ctl.approve_remote()
        settle_remote(ctl)
        sid = ctl.current.id
        call = provider.calls[-1]
        assert call["system"] == yapping.instructions(SessionSettings(style="debate"), web=True)   # layout and style only
        assert call["schema"] is None and call["web_search"] is True
        turns = ctl.turns(sid)
        assert [t["role"] for t in turns] == ["user", "assistant"] and turns[0]["route"] == "remote"
        assert turns[1]["text"].startswith("Caesar broke")
        assert ctl.chat_proposals(sid) == []            # the provider's Dot message and goal note are dropped
        assert result["danger"] is False
        # the next remote turn in the same session resumes the same provider conversation, without a new review
        seen = len(events)
        ctl.prepare_remote("And Augustus?")
        settle_remote(ctl)
        kinds = [e.kind for e in events[seen:]]
        assert "remote_review" not in kinds and "remote_sent" in kinds and kinds[-1] == "reply"
        assert provider.calls[-1]["cid"] == call["cid"] and provider.calls[-1]["create"] is False
        # closing still writes nothing
        ctl.end_session()
        settle_remote(ctl)
        assert ctl.session(sid)["state"] == "reviewed" and ctl.last_commit(sid) is None
        assert ctl.context(study)["body"] == "We are on the late Republic."
    finally:
        ctl.shutdown()


# ---------------------------------------------------------------- the desktop window

@pytest.fixture
def window(env):
    import gc
    import tkinter as tk
    from app.ui.app_window import AppWindow
    error = None
    for _ in range(3):
        try:
            root = tk.Tk()
            break
        except tk.TclError as e:
            error = e
    else:
        pytest.skip(f"no display for Tk: {error}")
    root.withdraw()
    ctl, runner, _ = env
    app = AppWindow(root, ctl)
    settle(ctl)
    root.update()
    yield app
    root.destroy()
    del app, root
    gc.collect()


def pump(app):
    for _ in range(3):
        settle(app.ctl)
        app.root.update()


def test_window_yapping_session_from_mode_choice_to_close(window):
    app = window
    conv = app.conversation
    assert conv.storage_row.winfo_manager() and conv.mode_var.get() == "formal"
    conv.mode_var.set("yapping")
    conv._mode_changed()
    pump(app)
    assert app.ctl.current.mode == "yapping"
    assert not conv.feeling_btn.winfo_manager()                  # no feeling needed
    assert "Yapping: Explore" in conv.storage_lbl.cget("text")
    assert conv.end_btn.cget("text") == "Close session"
    assert "What shall we talk about?" in conv.text.get("1.0", "end")
    labels = [conv.options_menu.entrycget(i, "label") for i in range(conv.options_menu.index("end") + 1)
              if conv.options_menu.type(i) != "separator"]
    assert {"Debate", "Learn", "Explore"} <= set(labels)
    assert not any(label.startswith("Reflection approach") for label in labels)
    conv.input.insert("1.0", "Was the French Revolution worth it?")
    conv.send_or_stop()
    pump(app)
    assert [t["role"] for t in app.ctl.turns()] == ["user", "assistant"]
    assert not conv.storage_row.winfo_manager()                  # the mode is fixed now
    conv.end_session()
    pump(app)
    assert app.page_name == "conversation"                        # no summary page for yapping
    assert app.ctl.session()["state"] == "reviewed"
    assert "Nothing was written" in conv.ended_lbl.cget("text")
    assert not conv.summary_btn.winfo_manager()
    assert "Nothing was written" in conv.status_lbl.cget("text")
    assert "Yapping" in app.sessions.tree.item(app.ctl.current.id, "text")
