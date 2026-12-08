"""Phone access across its boundaries: real HTTP on loopback, the login account and tokens, the bridge to the
UI thread (played here by a loop thread), the controller with temporary storage and a fake local model runner.
Synthetic conversations and credentials only."""
import gc
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from app.controller import Controller
from app.domain import Feeling
from app.phone_api import PhoneApi
from app.phone_auth import LoginThrottle, PhoneAccount
from app.phone_server import Bridge, PhoneServer
from app.secret_store import MemoryStore

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery"


class FakeRunner:
    def __init__(self):
        self.replies = []
        self.block = None

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        if self.block is not None:
            self.block.wait(5)
        reply = self.replies.pop(0) if self.replies else "What part feels hardest today?"
        return reply, 10


class Phone:
    """A minimal client, like the Android app."""

    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"
        self.token = None

    def call(self, method, path, body=None, token=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        tok = token if token is not None else self.token
        if tok:
            req.add_header("Authorization", f"Bearer {tok}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read() or b"{}"), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}"), dict(e.headers)

    def login(self, username="me", password=PASSWORD):
        status, body, _ = self.call("POST", "/api/login", {"username": username, "password": password}, token="")
        if status == 200:
            self.token = body["token"]
        return status, body

    def wait_for(self, sid, done, timeout=5):
        end = time.time() + timeout
        version = None
        while time.time() < end:
            q = f"?wait=2&since={version}" if version is not None else ""
            status, view, _ = self.call("GET", f"/api/sessions/{sid}{q}")
            assert status == 200
            if done(view):
                return view
            version = view["version"]
        raise AssertionError("the session did not reach the expected state")


@pytest.fixture
def world(tmp_path):
    runner = FakeRunner()
    ctl = Controller(str(tmp_path), client=runner, secrets=MemoryStore())
    bridge = Bridge()
    api = PhoneApi(ctl)
    ctl.listener = lambda e: (api.on_event(e), bridge.changed())
    account = PhoneAccount(MemoryStore(), iterations=1000)
    account.set("me", PASSWORD)
    server = PhoneServer(api, bridge, account, host="127.0.0.1", port=0,
                         throttle=LoginThrottle(per_address=3, overall=50, window=600))
    server.start()
    stop = threading.Event()

    def ui_thread():
        while not stop.is_set():
            bridge.drain()
            ctl.jobs.drain()
            time.sleep(0.005)

    ui = threading.Thread(target=ui_thread, daemon=True)
    ui.start()
    phone = Phone(server.port)
    phone.on_ui = lambda fn: bridge.call(fn)        # controller calls from the test run on the "UI thread"
    yield phone, ctl, runner, server
    server.stop()
    stop.set()
    ui.join(2)
    ctl.shutdown()


def saved_session(phone, ctl, text="I opened the practice sheet today."):
    """A saved session with one answered turn, made on the PC side."""
    def start():
        ctl.new_session("saved")
        ctl.set_settings(feeling=Feeling.READY)
        ctl.send(text)
        return ctl.current.id

    sid = phone.on_ui(start)
    end = time.time() + 5
    while phone.on_ui(lambda: ctl.pending is not None) and time.time() < end:
        time.sleep(0.01)
    return sid


def test_everything_needs_a_valid_login(world):
    phone, _, _, _ = world
    assert phone.call("GET", "/api/sessions")[0] == 401
    assert phone.call("GET", "/api/sessions", token="made-up")[0] == 401
    assert phone.login(password="wrong password")[0] == 401
    assert phone.login(username="someone")[0] == 401
    status, body = phone.login()
    assert status == 200 and body["username"] == "me" and body["expires_in"] > 0
    assert phone.call("GET", "/api/sessions")[0] == 200
    assert phone.call("POST", "/api/logout", {})[0] == 200
    assert phone.call("GET", "/api/sessions")[0] == 401


def test_repeated_wrong_passwords_are_throttled(world):
    phone, _, _, _ = world
    for _ in range(3):
        assert phone.login(password="wrong password")[0] == 401
    status, body, headers = phone.call("POST", "/api/login", {"username": "me", "password": PASSWORD}, token="")
    assert status == 429 and int(headers["Retry-After"]) > 0


def test_stopping_the_server_ends_logins(world):
    phone, _, _, server = world
    phone.login()
    server.stop()
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(phone.base + "/api/sessions", timeout=2)


def test_lists_saved_sessions_by_name_and_brings_one(world):
    phone, ctl, runner, _ = world
    sid = saved_session(phone, ctl)
    phone.on_ui(lambda: (ctl.new_session("session_only"), ctl.set_settings(feeling=Feeling.SAD),
                         ctl.write_journal("Only in memory")))
    phone.login()
    status, body, headers = phone.call("GET", "/api/sessions")
    assert status == 200 and headers["Cache-Control"] == "no-store"
    assert [s["id"] for s in body["sessions"]] == [sid]          # session-only chats stay on the PC
    assert set(body["sessions"][0]) >= {"id", "title", "state", "updated_utc"}
    status, view, _ = phone.call("GET", f"/api/sessions/{sid}")
    assert status == 200
    assert [(t["role"], t["text"]) for t in view["turns"]] == [
        ("user", "I opened the practice sheet today."), ("assistant", "What part feels hardest today?")]
    assert view["session"]["feeling"] == "ready" and view["busy"] is False
    assert phone.call("GET", "/api/sessions/no-such-id")[0] == 404


def test_talking_in_a_brought_session_saves_on_the_pc(world):
    phone, ctl, runner, _ = world
    sid = saved_session(phone, ctl)
    phone.on_ui(lambda: ctl.new_session("saved"))  # the PC is on another (empty) session
    phone.login()
    runner.replies = ["Which question is next?"]
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "  I did the first question.  "})
    assert status == 200 and body["session_id"] == sid and body["danger"] is False
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 4)
    assert view["turns"][-2]["text"] == "I did the first question."
    assert view["turns"][-1]["text"] == "Which question is next?"
    assert ctl.current.id == sid                   # the PC window follows the phone
    assert [t["text"] for t in ctl.turns(sid)][-1] == "Which question is next?"


def test_new_session_from_the_phone_is_saved(world):
    phone, ctl, _, _ = world
    phone.login()
    status, body, _ = phone.call("POST", "/api/sessions/new/messages", {"text": "Hello"})
    assert status == 400 and "feeling" in body["error"]
    status, body, _ = phone.call("POST", "/api/sessions/new/messages",
                                 {"text": "Some days I want to die.", "feeling": "depressed", "depth": "light"})
    assert status == 200 and body["danger"] is True
    sid = body["session_id"]
    phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    s = ctl.session(sid)
    assert s["persistence"] == "saved" and s["feeling"] == "depressed" and s["depth"] == "light"


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "   "}, {"text": 5}, {"text": "x" * 8001},
                                  {"text": "Hi", "feeling": "angry"}, {"text": "Hi", "depth": "bottomless"}])
def test_bad_messages_are_refused(world, body):
    phone, ctl, runner, _ = world
    sid = saved_session(phone, ctl)
    phone.login()
    assert phone.call("POST", f"/api/sessions/{sid}/messages", body)[0] == 400


def test_bad_requests(world):
    phone, ctl, runner, server = world
    phone.login()
    req = urllib.request.Request(phone.base + "/api/sessions/new/messages", data=b"{not json", method="POST",
                                 headers={"Authorization": f"Bearer {phone.token}"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=5)
    assert e.value.code == 400
    big = urllib.request.Request(phone.base + "/api/sessions/new/messages", data=b"x" * 70000, method="POST",
                                 headers={"Authorization": f"Bearer {phone.token}"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(big, timeout=5)
    assert e.value.code == 413
    assert phone.call("GET", "/api/nothing-here")[0] == 404
    assert phone.call("DELETE", "/api/sessions")[0] in (404, 405, 501)


def test_second_message_while_a_reply_is_prepared_conflicts(world):
    phone, ctl, runner, _ = world
    sid = saved_session(phone, ctl)
    phone.login()
    runner.block = threading.Event()
    assert phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "One"})[0] == 200
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "Two"})
    assert status == 409 and body["error"]
    view = phone.call("GET", f"/api/sessions/{sid}")[1]
    assert view["busy"] is True
    assert phone.call("POST", f"/api/sessions/{sid}/stop", {})[0] == 200
    runner.block.set()
    view = phone.wait_for(sid, lambda v: not v["busy"])
    assert view["turns"][-1]["delivery"] == "stopped"


def test_end_session_commits_on_the_pc_and_can_continue(world):
    phone, ctl, runner, _ = world
    study = phone.on_ui(lambda: ctl.create_context("Study", "Second year."))
    sid = saved_session(phone, ctl)
    phone.on_ui(lambda: ctl.new_session("saved"))
    phone.login()
    runner.replies = [json.dumps({"summary": "You talked about the practice sheet.",
                                  "contexts": [{"context": "C1", "text": "Starting small helps."}], "goals": []})]
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/end", {})
    assert status == 200
    view = phone.wait_for(sid, lambda v: v["session"]["state"] == "reviewed")
    assert view["commit"]["summary"] == "You talked about the practice sheet."
    assert ctl.session(sid)["summary"] == "You talked about the practice sheet."
    assert phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "One more thing"})[0] == 400
    assert phone.call("POST", f"/api/sessions/{sid}/end", {})[0] == 400
    assert phone.call("POST", f"/api/sessions/{sid}/continue", {})[0] == 200
    assert ctl.session(sid)["state"] == "open"
    assert phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "One more thing"})[0] == 200
    assert phone.on_ui(lambda: ctl.context(study))["body"].endswith("Starting small helps.")


def test_failed_summary_is_reported_and_can_be_retried(world):
    phone, ctl, runner, _ = world
    sid = saved_session(phone, ctl)
    phone.login()
    runner.replies = ["this is not json"]
    assert phone.call("POST", f"/api/sessions/{sid}/end", {})[0] == 200
    view = phone.wait_for(sid, lambda v: v["review"] == "failed")
    assert view["session"]["state"] == "ended"
    runner.replies = [json.dumps({"summary": "Second try.", "contexts": [], "goals": []})]
    assert phone.call("POST", f"/api/sessions/{sid}/end", {})[0] == 200
    view = phone.wait_for(sid, lambda v: v["session"]["state"] == "reviewed")
    assert view["commit"]["summary"] == "Second try." and view["review"] is None


def test_long_poll_returns_on_change(world):
    phone, ctl, runner, _ = world
    sid = saved_session(phone, ctl)
    phone.login()
    version = phone.call("GET", f"/api/sessions/{sid}")[1]["version"]
    t0 = time.time()
    status, view, _ = phone.call("GET", f"/api/sessions/{sid}?wait=1&since={version}")
    assert status == 200 and time.time() - t0 >= 0.9          # nothing changed: waits the full time
    runner.block = threading.Event()
    phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "Next"})
    version = phone.call("GET", f"/api/sessions/{sid}")[1]["version"]
    threading.Timer(0.3, runner.block.set).start()
    t0 = time.time()
    view = phone.call("GET", f"/api/sessions/{sid}?wait=5&since={version}")[1]
    assert time.time() - t0 < 4


# ---------------------------------------------------------------- the desktop window

@pytest.fixture
def window(tmp_path, monkeypatch):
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
    runner = FakeRunner()
    ctl = Controller(str(tmp_path), client=runner, secrets=MemoryStore())
    ctl.set_pref("phone_port", "0")
    monkeypatch.setattr(AppWindow, "phone_host", "127.0.0.1")
    monkeypatch.setattr("app.phone_auth.ITERATIONS", 1000)
    a = AppWindow(root, ctl)
    yield a
    a.stop_phone_server()
    ctl.shutdown()
    root.destroy()
    del a, root
    gc.collect()      # free Tk objects on this (the main) thread, not later on a server thread: Tcl aborts on that


def in_background(fn):
    """Runs a phone request on another thread while the test thread plays the Tk main loop."""
    box = {}
    t = threading.Thread(target=lambda: box.setdefault("result", fn()), daemon=True)
    t.start()
    return t, box


def run_ui(app, until, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        app.root.update()
        app.ctl.jobs.drain()
        if until():
            return
        time.sleep(0.01)
    raise AssertionError("the window didn't get there")


def test_server_button_needs_an_account_and_serves_the_phone(window):
    from app.phone_auth import PhoneAccount
    app = window
    app.show_page("settings")
    with pytest.raises(ValueError):
        app.start_phone_server()
    PhoneAccount(app.ctl.secrets, iterations=1000).set("me", PASSWORD)
    app.start_phone_server()
    app.pages["settings"].refresh()
    assert app.phone is not None and app.phone.running
    phone = Phone(app.phone.port)
    t, box = in_background(phone.login)
    run_ui(app, lambda: not t.is_alive())
    assert box["result"][0] == 200
    t, box = in_background(lambda: phone.call("POST", "/api/sessions/new/messages",
                                              {"text": "I want to plan my week.", "feeling": "ready"}))
    run_ui(app, lambda: not t.is_alive() and app.ctl.pending is None and len(app.ctl.turns()) == 2)
    sid = box["result"][1]["session_id"]
    assert app.ctl.current.id == sid
    assert app.conversation.title_lbl.cget("text") == app.ctl.session(sid)["title"]
    app.stop_phone_server()
    assert app.phone is None
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(phone.base + "/api/sessions", timeout=2)


def test_stopping_with_an_open_keep_alive_connection_is_quick_and_refuses_it(world):
    import http.client
    phone, _, _, server = world
    phone.login()
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    conn.request("GET", "/api/sessions", headers={"Authorization": f"Bearer {phone.token}"})
    first = conn.getresponse()
    first.read()
    assert first.status == 200                      # the connection stays open (HTTP/1.1 keep-alive)
    t0 = time.time()
    server.stop()
    assert time.time() - t0 < 3
    try:
        conn.request("POST", "/api/login", body=json.dumps({"username": "me", "password": PASSWORD}),
                     headers={"Content-Type": "application/json"})
        status = conn.getresponse().status
    except (ConnectionError, http.client.HTTPException, OSError):
        status = None
    assert status in (None, 503)
    conn.close()


# ---------------------------------------------------------------- options, goals and undo from the phone

def test_planning_lists_contexts_and_active_goals_and_ticks_milestones(world):
    phone, ctl, _, _ = world
    study = phone.on_ui(lambda: ctl.create_context("Study", "Second year."))
    gid = phone.on_ui(lambda: ctl.add_goal("Practice twice a week", [study], outcome="Ready for the exam",
                                           milestones=[{"title": "Open the practice sheet"},
                                                       {"title": "Book the exam"}]))
    done = phone.on_ui(lambda: ctl.add_goal("Old goal", [study], milestones=[{"title": "Done"}]))
    phone.on_ui(lambda: (ctl.set_milestone_status(ctl.milestones(done)[0]["id"], "met"), ctl.complete_goal(done)))
    phone.login()
    status, body, _ = phone.call("GET", "/api/planning")
    assert status == 200
    assert [(c["name"], c["body"]) for c in body["contexts"]] == [("Study", "Second year.")]
    assert [g["title"] for g in body["goals"]] == ["Practice twice a week"]      # achievements left out
    goal = body["goals"][0]
    assert goal["outcome"] == "Ready for the exam" and goal["context_ids"] == [study]
    assert [m["met"] for m in goal["milestones"]] == [False, False] and goal["progress"]["total"] == 2
    first = goal["milestones"][0]["id"]
    status, progress, _ = phone.call("POST", f"/api/milestones/{first}", {"met": True})
    assert status == 200 and progress["met"] == 1 and progress["all_met"] is False
    assert phone.on_ui(lambda: ctl.goal_progress(gid))["met"] == 1
    assert phone.call("POST", f"/api/milestones/{first}", {"met": "yes"})[0] == 400
    assert phone.call("POST", "/api/milestones/no-such-id", {"met": True})[0] == 404
    assert phone.call("POST", f"/api/milestones/{first}", {"met": False})[1]["met"] == 0


def test_options_and_contexts_for_new_and_open_sessions(world):
    phone, ctl, _, _ = world
    study = phone.on_ui(lambda: ctl.create_context("Study", "Second year."))
    health = phone.on_ui(lambda: ctl.create_context("Health", ""))
    phone.login()
    status, body, _ = phone.call("POST", "/api/sessions/new/messages",
                                 {"text": "Hi", "feeling": "tired", "context_ids": [study]})
    assert status == 200
    sid = body["session_id"]
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    assert view["session"]["context_ids"] == [study]
    status, _, _ = phone.call("POST", f"/api/sessions/{sid}/options",
                              {"depth": "deep", "feeling": "ready", "context_ids": [health]})
    assert status == 200
    view = phone.call("GET", f"/api/sessions/{sid}")[1]
    assert view["session"]["depth"] == "deep" and view["session"]["feeling"] == "ready"
    assert view["session"]["context_ids"] == [health]
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"context_ids": ["gone"]})[0] == 400
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"context_ids": "Study"})[0] == 400
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"depth": "bottomless"})[0] == 400
    assert phone.call("POST", "/api/sessions/new/messages",
                      {"text": "Hi", "feeling": "tired", "context_ids": ["gone"]})[0] == 400


def test_undo_from_the_phone_restores_contexts(world):
    phone, ctl, runner, _ = world
    study = phone.on_ui(lambda: ctl.create_context("Study", "Second year."))
    phone.login()
    sid = phone.call("POST", "/api/sessions/new/messages",
                     {"text": "I did one question.", "feeling": "ready", "context_ids": [study]})[1]["session_id"]
    phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    assert phone.call("POST", f"/api/sessions/{sid}/undo", {})[0] == 400        # nothing committed yet
    runner.replies = [json.dumps({"summary": "One question.",
                                  "contexts": [{"context": "C1", "text": "One question works."}], "goals": []})]
    phone.call("POST", f"/api/sessions/{sid}/end", {})
    view = phone.wait_for(sid, lambda v: v["session"]["state"] == "reviewed")
    assert view["commit"]["contexts"] == ["Study"] and view["commit"]["undone"] is False
    assert phone.on_ui(lambda: ctl.context(study))["body"] != "Second year."
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/undo", {})
    assert status == 200 and body["restored"] == ["Study"]
    assert phone.on_ui(lambda: ctl.context(study))["body"] == "Second year."
    view = phone.call("GET", f"/api/sessions/{sid}")[1]
    assert view["commit"]["undone"] is True and view["commit"]["summary"] == "One question."
    assert phone.call("POST", f"/api/sessions/{sid}/undo", {})[0] == 400        # only once


# ---------------------------------------------------------------- approach and settings from the phone

def test_approach_for_new_and_open_sessions(world):
    phone, ctl, _, _ = world
    phone.login()
    status, body, _ = phone.call("POST", "/api/sessions/new/messages",
                                 {"text": "Hi", "feeling": "lost", "approach": "solution_focused"})
    assert status == 200
    sid = body["session_id"]
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    assert view["session"]["approach"] == "solution_focused"
    assert json.loads(ctl.turns(sid)[0]["settings_json"])["approach"] == "solution_focused"
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"approach": "cbt"})[0] == 200
    assert phone.call("GET", f"/api/sessions/{sid}")[1]["session"]["approach"] == "cbt"
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"approach": "made_up"})[0] == 400
    assert phone.call("POST", "/api/sessions/new/messages",
                      {"text": "Hi", "feeling": "lost", "approach": 3})[0] == 400


def test_settings_default_approach_and_model(world):
    from app import approaches
    phone, ctl, _, _ = world
    phone.on_ui(lambda: setattr(ctl, "available_models", ["qwen3.5:9b", "gemma4:12b"]))
    phone.login()
    status, s, _ = phone.call("GET", "/api/settings")
    assert status == 200
    assert [a["id"] for a in s["approaches"]] == [a.id for a in approaches.APPROACHES]
    assert set(s["approaches"][0]) == {"id", "label", "term", "description"}     # no prompt instructions
    assert s["default_approach"] == approaches.DEFAULT_ID and s["model"] == "qwen3.5:9b"
    assert s["models"] == ["qwen3.5:9b", "gemma4:12b"]
    status, s, _ = phone.call("POST", "/api/settings", {"default_approach": "narrative", "model": "gemma4:12b"})
    assert status == 200 and s["default_approach"] == "narrative" and s["model"] == "gemma4:12b"
    assert phone.on_ui(lambda: (ctl.pref("default_approach"), ctl.pref("model"))) == ("narrative", "gemma4:12b")
    assert phone.call("POST", "/api/settings", {"model": "not-installed"})[0] == 400
    assert phone.call("POST", "/api/settings", {"default_approach": "made_up"})[0] == 400
    assert phone.on_ui(lambda: ctl.pref("model")) == "gemma4:12b"
    # a new session from the phone without an approach starts with the default
    sid = phone.call("POST", "/api/sessions/new/messages", {"text": "Hi", "feeling": "sad"})[1]["session_id"]
    assert phone.call("GET", f"/api/sessions/{sid}")[1]["session"]["approach"] == "narrative"


# ---------------------------------------------------------------- yapping from the phone

def test_yapping_session_from_the_phone(world):
    phone, ctl, _, _ = world
    study = phone.on_ui(lambda: ctl.create_context("History class", "The late Republic."))
    phone.login()
    assert phone.call("POST", "/api/sessions/new/messages", {"text": "Hi", "mode": "chatty"})[0] == 400
    assert phone.call("POST", "/api/sessions/new/messages",
                      {"text": "Hi", "feeling": "sad", "style": "debate"})[0] == 400       # formal has no style
    status, body, _ = phone.call("POST", "/api/sessions/new/messages",
                                 {"text": "Was Caesar a tyrant?", "mode": "yapping", "style": "debate",
                                  "context_ids": [study]})
    assert status == 200                                                  # no feeling needed
    sid = body["session_id"]
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    assert view["session"]["mode"] == "yapping" and view["session"]["style"] == "debate"
    assert phone.call("GET", "/api/sessions")[1]["sessions"][0]["mode"] == "yapping"
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"style": "learn"})[0] == 200
    assert phone.call("GET", f"/api/sessions/{sid}")[1]["session"]["style"] == "learn"
    assert phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "Hi", "mode": "formal"})[0] == 400
    status, _, _ = phone.call("POST", f"/api/sessions/{sid}/end", {})
    assert status == 200
    view = phone.call("GET", f"/api/sessions/{sid}")[1]
    assert view["session"]["state"] == "reviewed" and view["commit"] is None and view["review"] is None
    assert phone.on_ui(lambda: ctl.context(study))["body"] == "The late Republic."
    assert phone.call("POST", f"/api/sessions/{sid}/undo", {})[0] == 400               # nothing to undo
    styles = phone.call("GET", "/api/settings")[1]["yapping_styles"]
    assert [s["id"] for s in styles] == ["debate", "learn", "explore"]


def test_formal_sessions_still_need_a_feeling_and_have_no_style(world):
    phone, ctl, _, _ = world
    phone.login()
    sid = phone.call("POST", "/api/sessions/new/messages", {"text": "Hi", "feeling": "ready"})[1]["session_id"]
    phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    view = phone.call("GET", f"/api/sessions/{sid}")[1]
    assert view["session"]["mode"] == "formal" and view["session"]["style"] is None
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"style": "debate"})[0] == 400


# ---------------------------------------------------------------- remote-assisted turns from the phone

@pytest.fixture
def remote_world(tmp_path):
    from test_remote_integration import FakeProvider
    from app import providers
    runner, provider = FakeRunner(), FakeProvider()
    ctl = Controller(str(tmp_path), client=runner, secrets=MemoryStore(), adapters=lambda pid: provider)
    ctl.set_remote_provider("claude-sonnet-5-5")
    ctl.provider_status = {s.id: providers.Availability(True, "", "fake 1.0") for s in providers.SPECS}
    bridge = Bridge()
    api = PhoneApi(ctl)
    ctl.listener = lambda e: (api.on_event(e), bridge.changed())
    account = PhoneAccount(MemoryStore(), iterations=1000)
    account.set("me", PASSWORD)
    server = PhoneServer(api, bridge, account, host="127.0.0.1", port=0)
    server.start()
    stop = threading.Event()

    def ui_thread():
        while not stop.is_set():
            bridge.drain()
            ctl.jobs.drain()
            time.sleep(0.005)

    ui = threading.Thread(target=ui_thread, daemon=True)
    ui.start()
    phone = Phone(server.port)
    phone.on_ui = lambda fn: bridge.call(fn)
    phone.login()
    yield phone, ctl, provider
    server.stop()
    stop.set()
    ui.join(2)
    ctl.shutdown()


def test_phone_remote_turn_is_reviewed_on_the_phone_then_sent_by_the_pc(remote_world):
    phone, ctl, provider = remote_world
    study = phone.on_ui(lambda: ctl.create_context("History class", "The late Republic."))
    status, s, _ = phone.call("GET", "/api/settings")
    assert s["remote"]["provider"] and s["remote"]["available"] is True
    status, body, _ = phone.call("POST", "/api/sessions/new/messages",
                                 {"text": "Was Caesar a tyrant?", "mode": "yapping", "route": "remote",
                                  "context_ids": [study]})
    assert status == 200 and body["remote"] is True and body["turn_id"] is None
    sid = body["session_id"]
    view = phone.wait_for(sid, lambda v: v["remote"]["state"] == "review")
    assert view["session"]["route"] == "remote" and view["remote"]["provider"]
    sections = {sec["key"]: sec for sec in view["remote"]["request"]["sections"]}
    assert "message" in sections and sections["message"]["removable"] is False
    assert "context:" + study in sections and sections["context:" + study]["removable"] is True
    assert view["remote"]["request"]["text"].endswith("Was Caesar a tyrant?")      # just the message, no workflow
    assert provider.calls == []                                  # nothing sent before approval
    # approve without the context block
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/approve", {"remove": ["context:" + study]})
    assert status == 200 and body["turn_id"]
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    assert "The late Republic." not in provider.calls[0]["prompt"]
    assert [t["route"] for t in view["turns"]] == ["remote", "remote"]
    assert view["remote"]["state"] is None
    # the context was left out, so a request that includes it needs a new review
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "And Augustus?"})
    assert status == 200 and body["remote"] is True
    phone.wait_for(sid, lambda v: v["remote"]["state"] == "review")
    assert phone.call("POST", f"/api/sessions/{sid}/approve", {})[0] == 200
    phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 4)
    assert "The late Republic." in provider.calls[1]["prompt"] and provider.calls[1]["create"] is False
    # the same sources again: no review, sent straight away
    assert phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "And Nero?"})[0] == 200
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 6)
    assert len(provider.calls) == 3 and view["remote"]["state"] is None


def test_phone_can_decline_a_remote_request(remote_world):
    phone, ctl, provider = remote_world
    sid = phone.call("POST", "/api/sessions/new/messages",
                     {"text": "Hello", "feeling": "ready", "route": "remote"})[1]["session_id"]
    phone.wait_for(sid, lambda v: v["remote"]["state"] == "review")
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/decline", {})
    assert status == 200 and body["text"] == "Hello"
    assert provider.calls == []
    assert phone.on_ui(lambda: ctl.prepared) is None
    assert phone.call("POST", f"/api/sessions/{sid}/approve", {})[0] in (400, 404)    # nothing waiting


def test_phone_route_option_and_its_refusals(remote_world):
    phone, ctl, _ = remote_world
    sid = phone.call("POST", "/api/sessions/new/messages", {"text": "Hi", "feeling": "sad"})[1]["session_id"]
    view = phone.wait_for(sid, lambda v: not v["busy"] and len(v["turns"]) == 2)
    assert view["session"]["route"] == "local" and view["turns"][1]["route"] == "local"
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"route": "remote"})[0] == 200
    assert phone.call("GET", f"/api/sessions/{sid}")[1]["session"]["route"] == "remote"
    assert phone.call("POST", f"/api/sessions/{sid}/options", {"route": "moon"})[0] == 400
    phone.on_ui(lambda: ctl.set_remote_provider(""))
    status, body, _ = phone.call("POST", f"/api/sessions/{sid}/messages", {"text": "Hi"})
    assert status == 400 and "provider" in body["error"]
    assert phone.call("GET", "/api/settings")[1]["remote"]["available"] is False


def test_remote_failure_reaches_the_phone(remote_world):
    phone, ctl, provider = remote_world
    from app import providers
    provider.replies = [providers.ProviderError("unavailable", "Claude Code is not installed")]
    sid = phone.call("POST", "/api/sessions/new/messages",
                     {"text": "Hi", "mode": "yapping", "route": "remote"})[1]["session_id"]
    phone.wait_for(sid, lambda v: v["remote"]["state"] == "review")
    phone.call("POST", f"/api/sessions/{sid}/approve", {})
    view = phone.wait_for(sid, lambda v: not v["busy"] and v["turns"] and v["turns"][-1]["delivery"] == "unanswered")
    assert view["turns"][-1]["route"] == "remote"


def test_window_leaves_phone_remote_reviews_to_the_phone(window):
    from app.controller import Event
    app = window
    opened = []
    app.conversation.on_remote_review = lambda: opened.append("review")
    app.conversation.on_remote_failed = lambda message: opened.append("failed")
    app.on_event(Event("remote_review", "", {"origin": "phone"}))
    app.on_event(Event("remote_failed", "", {"origin": "phone", "message": "x"}))
    app.root.update()
    assert opened == []
    app.on_event(Event("remote_review", "", {"origin": "pc"}))
    app.root.update()
    assert opened == ["review"]
