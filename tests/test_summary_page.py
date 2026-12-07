"""The Session summary page in each state of End session. Needs a Tk display; skipped without one.
Temporary storage, a fake local model, synthetic text only."""
import json
import time
import tkinter as tk
from tkinter import ttk

import pytest

from app import session_commit
from app.controller import Controller
from app.domain import Feeling


class Local:
    def __init__(self):
        self.commit = {"summary": "You talked about the exam.\n\nYou decided to revise chapter 4.",
                       "contexts": [{"context": "C1", "text": "I booked the exam."}], "goals": []}

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        if json_schema is session_commit.COMMIT_SCHEMA:
            return json.dumps(self.commit), 5
        return "A reply.", 5


def settle(ctl):
    for _ in range(500):
        ctl.jobs.drain()
        if ctl.jobs.pending == 0:
            ctl.jobs.drain()
            return
        time.sleep(0.01)


@pytest.fixture
def app(tmp_path):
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
    local = Local()
    ctl = Controller(str(tmp_path), client=local)
    a = AppWindow(root, ctl)
    a.local = local
    yield a
    ctl.shutdown()
    root.destroy()


def texts(widget):
    out = []
    for w in widget.winfo_children():
        if isinstance(w, (ttk.Label, ttk.Button)):
            out.append(str(w.cget("text")))
        out += texts(w)
    return out


def start(app, persistence="saved"):
    ctl = app.ctl
    ctl.new_session(persistence)
    study = ctl.create_context("Study", "Second year.")
    ctl.select_context(study)
    ctl.set_settings(feeling=Feeling.READY)
    ctl.write_journal("I booked the exam.")
    return study


def test_open_session_explains_the_commit(app):
    start(app)
    page = app.pages["summary"]
    page.refresh()
    shown = " ".join(texts(page.body))
    assert "like a commit" in shown and "End session" in shown


def test_committed_session_shows_summary_changes_undo_and_continue(app):
    study = start(app)
    app.ctl.end_session()
    settle(app.ctl)
    page = app.pages["summary"]
    page.refresh()
    shown = texts(page.body)
    assert "You talked about the exam." in shown and "You decided to revise chapter 4." in shown
    assert "Study: I booked the exam." in shown
    assert {"Continue session", "Undo changes to contexts and goals", "Open contexts"} <= set(shown)
    page._undo()
    assert app.ctl.context(study)["body"] == "Second year."
    assert "Undo changes to contexts and goals" not in texts(page.body)
    page._continue()
    assert app.ctl.session()["state"] == "open"


def test_session_only_asks_before_saving(app):
    study = start(app, "session_only")
    app.ctl.end_session()
    settle(app.ctl)
    page = app.pages["summary"]
    page.refresh()
    shown = texts(page.body)
    assert "Save to this device" in shown and "Don't save" in shown and "Study: I booked the exam." in shown
    assert app.ctl.context(study)["version"] == 1
    page._done(lambda: app.ctl.save_pending_commit(page.sid), "Saved")
    assert app.ctl.context(study)["version"] == 2 and app.ctl.session()["state"] == "reviewed"


def test_failed_summary_offers_retry_and_writing_it_yourself(app):
    start(app)
    app.local.commit = None                                   # json "null": unusable
    app.ctl.end_session()
    settle(app.ctl)
    page = app.pages["summary"]
    page.refresh()
    assert {"Retry", "Write summary myself", "End without a summary"} <= set(texts(page.body))
    page._write_myself()
    assert "Save summary" in texts(page.body)
