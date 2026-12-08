"""Messages for Dot through the chat: the local model routes the message, the answering model (the local model,
or a fake remote provider) writes the answer and the message for Dot in one output, and the app sends the Dot
part to a mocked Slack Web API on its own. Temporary storage, an in-memory credential store and a scripted
local model. Synthetic text only; nothing is sent anywhere."""
import json
import socket
import threading
import time
import urllib.parse

import pytest

from app import providers, router, secret_store, session_commit
from app import proposals as proposals_mod
from app import slack_dot as sd
from app.controller import Controller
from app.domain import Feeling

pytestmark = pytest.mark.integration


def quoted(route, messages):
    """A scripted route as the real router answers: True becomes the user's whole message as the quote."""
    message = messages[1]["content"].rsplit("<<", 1)[1].rsplit(">>", 1)[0]
    return json.dumps({k: (message if v is True else (v or "")) for k, v in route.items()})

ME = {"ok": True, "user_id": "U0ME12345", "team_id": "T0TEAM123", "team": "Synthetic Co", "user": "sam"}
DOT = {"id": "U0DOT1234", "name": "Dot", "profile": {"display_name": "Dot"}}
ASK = "I'm exhausted after this week. Add a study block with Jordan on Sunday at 10 to my calendar."
WORDED = "Please add a 2-hour study block with Jordan on Sunday at 10:00 to my schedule."
ANSWER = "That was a heavy week. I've passed the study block on to Dot."


class Slack:
    """Mocked Slack Web API with an optional gate that holds chat.postMessage until released."""

    def __init__(self):
        self.calls = []
        self.post_answer = {"ok": True, "channel": "D0DM12345", "ts": "1765000000.000100"}
        self.gate = None

    def transport(self, url, body, headers, timeout):
        method = url.rsplit("/", 1)[1]
        params = dict(urllib.parse.parse_qsl(body.decode()))
        self.calls.append((method, params))
        answers = {"auth.test": ME, "users.list": {"ok": True, "members": [DOT]},
                   "conversations.open": {"ok": True, "channel": {"id": "D0DM12345"}}}
        if method == "chat.postMessage":
            if self.gate is not None:
                self.gate.wait(5)
            if isinstance(self.post_answer, BaseException):
                raise self.post_answer
            answer = self.post_answer
        else:
            answer = answers[method]
        return 200, {"X-OAuth-Scopes": "chat:write,im:write,users:read"}, json.dumps(answer).encode()

    def posts(self):
        return [p for m, p in self.calls if m == "chat.postMessage"]


class Local:
    """Local model stand-in: a scripted route (None: unusable output, so the rules route), scripted routed
    answers in the router's format, and plain replies."""

    def __init__(self):
        self.route = {"dot": True, "goals": False}
        self.answers = []          # routed answers, in order; when empty, ANSWER with WORDED for Dot
        self.calls = []

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        if messages[0]["content"] == router.ROUTE_SYSTEM:
            self.calls.append("route")
            return ("not json" if self.route is None else quoted(self.route, messages)), 5
        if json_schema is session_commit.COMMIT_SCHEMA:
            return json.dumps({"summary": "You planned the week.", "contexts": [], "goals": []}), 5
        if json_schema is router.OUTPUT_SCHEMA:
            self.calls.append("routed")
            self.routed_messages = messages
            answer = self.answers.pop(0) if self.answers else {"answer": ANSWER, "dot": WORDED, "proposals": []}
            return json.dumps(answer), 5
        self.calls.append("plain")
        return "A plain local reply.", 5


class Provider:
    def __init__(self):
        self.replies, self.calls = [], []

    def check(self):
        return providers.Availability(True, "", "fake")

    def send(self, *, conversation_id, create, prompt, system, schema, cwd, token, timeout=300, on_conversation=None,
             web_search=False, effort=None):
        self.calls.append(prompt)
        reply = self.replies.pop(0) if self.replies else {"answer": "Okay.", "dot": "", "proposals": []}
        return providers.RemoteResult(reply, conversation_id)


def settle(ctl, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        ctl.jobs.drain()
        if ctl.jobs.pending == 0:
            ctl.jobs.drain()
            return
        time.sleep(0.01)
    raise AssertionError("background work did not finish")


def wait_for(ctl, condition, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        ctl.jobs.drain()
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("condition not reached")


def make(tmp_path, local=None):
    slack, events, opened, provider = Slack(), [], [], Provider()
    ctl = Controller(str(tmp_path), listener=events.append, client=local or Local(),
                     slack=lambda token: sd.SlackClient(token, transport=slack.transport),
                     secrets=secret_store.MemoryStore(), url_opener=opened.append, adapters=lambda pid: provider)
    ctl.set_settings(feeling=Feeling.READY)
    return ctl, slack, events, opened, provider


@pytest.fixture
def env(tmp_path):
    ctl, slack, events, opened, provider = make(tmp_path)
    ctl.setup_dot("xoxp-synthetic-token")
    settle(ctl)
    slack.calls.clear()
    yield ctl, slack, events, opened, provider
    ctl.shutdown()


def say(ctl, text):
    ctl.send(text)
    settle(ctl)


def dot_cards(ctl, statuses=("pending", "accepted", "dismissed")):
    return [c for c in ctl.chat_proposals(statuses=statuses) if c["kind"] == "dot_message"]


def card_after(ctl, text):
    say(ctl, text)
    [card] = dot_cards(ctl)
    return card


def result(events):
    return [e for e in events if e.kind == "dot_result"][-1].data


def reload(ctl, card):
    return next(c for c in dot_cards(ctl) if c["id"] == card["id"])


# ---------------------------------------------------------------- setup

def test_setup_saves_the_token_securely_and_the_verified_ids(tmp_path):
    ctl, slack, events, _, _ = make(tmp_path)
    ctl.setup_dot("xoxp-synthetic-token")
    settle(ctl)
    assert events[-1].data == {"ok": True, "mode": "auto"}
    dest = ctl.dot_destination()
    assert (dest.dot_id, dest.channel_id, dest.team_id) == ("U0DOT1234", "D0DM12345", "T0TEAM123")
    assert ctl.secrets.get("slack-user-token") == "xoxp-synthetic-token"
    assert "xoxp" not in json.dumps(dict(ctl.store.execute("SELECT key, value FROM prefs").fetchall()))
    ctl.forget_dot()
    assert ctl.dot_destination() is None and ctl.secrets.get("slack-user-token") is None
    ctl.shutdown()


def test_a_failed_check_saves_nothing(tmp_path):
    ctl, _, events, _, _ = make(tmp_path)
    ctl.setup_dot("xoxb-a-bot-token")
    settle(ctl)
    assert events[-1].data["ok"] is False and "bot token" in events[-1].data["message"]
    assert ctl.dot_destination() is None and ctl.secrets.get("slack-user-token") is None
    ctl.shutdown()


# ---------------------------------------------------------------- local sessions: route, answer, send

def test_a_dot_request_is_answered_and_the_dot_part_is_sent(env):
    ctl, slack, events, _, _ = env
    ctl.write_journal("A private journal entry that must never reach Slack.")
    ctl.create_context("Study", "Context text that must never reach Slack.")
    card = card_after(ctl, ASK)
    assert ctl.client.calls == ["route", "routed"]
    assert router.DOT_TASK in ctl.client.routed_messages[-1]["content"]
    reply = ctl.turns()[-1]
    assert reply["role"] == "assistant" and reply["text"] == ANSWER           # only the answer is shown as the reply
    assert card["turn_id"] == reply["id"] and card["payload"]["text"] == WORDED
    assert card["status"] == "accepted" and ctl.dot_card_state(card) == "sent"
    assert result(events) == {"proposal_id": card["id"], "state": "sent", "message": ""}
    assert slack.posts() == [{"channel": "D0DM12345", "text": WORDED, "unfurl_links": "false",
                              "unfurl_media": "false"}]
    everything = json.dumps(slack.calls)
    assert "journal entry" not in everything and "Context text" not in everything and "exhausted" not in everything
    with pytest.raises(ValueError):
        ctl.send_dot_card(card["id"])                   # a sent message is never sent again


def test_messages_without_a_dot_request_send_nothing(env):
    ctl, slack, _, _, _ = env
    ctl.client.route = {"dot": False, "goals": False}
    say(ctl, "I'm worried my schedule is too full this month.")      # passes the gate, the model says no
    say(ctl, "I feel flat today.")                                   # never reaches the model
    assert ctl.client.calls == ["route", "plain", "plain"]
    assert dot_cards(ctl) == [] and slack.posts() == []


def test_when_the_model_cannot_route_an_explicit_send_this_to_dot_still_works(env):
    ctl, slack, _, _, _ = env
    ctl.client.route = None
    ctl.client.answers = [{"answer": "Done.", "dot": "Hello Dot", "proposals": []}]
    card = card_after(ctl, "I'm fine. Send this to Dot: Hello Dot")
    assert card["payload"]["text"] == "Hello Dot" and slack.posts()[0]["text"] == "Hello Dot"


def test_an_answer_without_the_dot_part_sends_the_users_own_request(env):
    ctl, slack, _, _, _ = env
    ctl.client.route = {"dot": "Add a study block with Jordan on Sunday at 10 to my calendar.", "goals": ""}
    ctl.client.answers = [{"answer": "What would you like on the calendar?", "dot": "", "proposals": []}]
    card = card_after(ctl, ASK)
    assert router.DOT_TASK + ' Their request: "Add a study block' in ctl.client.routed_messages[-1]["content"]
    assert card["payload"]["text"] == "Add a study block with Jordan on Sunday at 10 to my calendar."
    assert card["payload"]["from_request"] is True
    assert [p["text"] for p in slack.posts()] == [card["payload"]["text"]]


def test_a_dot_part_the_router_did_not_ask_for_is_dropped(env):
    ctl, slack, _, _, _ = env
    ctl.client.route = {"dot": False, "goals": True}
    ctl.client.answers = [{"answer": "Okay.", "dot": "Book me a holiday.", "proposals": []}]
    say(ctl, "Change my goal, it's on my calendar anyway.")
    assert dot_cards(ctl) == [] and slack.posts() == []


def test_a_second_click_while_sending_is_refused(env):
    ctl, slack, _, _, _ = env
    slack.gate = threading.Event()                      # hold the automatic post
    ctl.send(ASK)
    wait_for(ctl, lambda: dot_cards(ctl) and ctl.dot_card_state(dot_cards(ctl)[0]) == "sending")
    [card] = dot_cards(ctl)
    with pytest.raises(RuntimeError):
        ctl.send_dot_card(card["id"])
    slack.gate.set()
    settle(ctl)
    assert len(slack.posts()) == 1 and ctl.dot_card_state(reload(ctl, card)) == "sent"


def test_uncertain_delivery_is_shown_and_only_resent_when_the_user_asks(env):
    ctl, slack, events, _, _ = env
    slack.post_answer = socket.timeout("timed out")
    card = card_after(ctl, ASK)
    assert result(events)["state"] == "unknown" and reload(ctl, card)["status"] == "accepted"
    with pytest.raises(ValueError):
        ctl.send_dot_card(card["id"])                   # never automatically
    assert len(slack.posts()) == 1
    slack.post_answer = {"ok": True, "channel": "D0DM12345", "ts": "2"}
    ctl.send_dot_card(card["id"], again=True)           # the user checked Slack and confirmed
    settle(ctl)
    assert result(events)["state"] == "sent" and len(slack.posts()) == 2


def test_not_sent_can_be_tried_again(env):
    ctl, slack, events, _, _ = env
    slack.post_answer = {"ok": False, "error": "ratelimited"}
    card = card_after(ctl, ASK)
    assert result(events)["state"] == "not_sent" and "rate" in result(events)["message"].lower()
    assert reload(ctl, card)["status"] == "pending"
    slack.post_answer = {"ok": True, "channel": "D0DM12345", "ts": "3"}
    ctl.send_dot_card(card["id"])
    settle(ctl)
    assert result(events)["state"] == "sent" and len(slack.posts()) == 2


def test_permission_refusal_becomes_a_manual_handoff(env):
    ctl, slack, events, opened, _ = env
    slack.post_answer = {"ok": False, "error": "cannot_dm_bot"}
    card_after(ctl, ASK)
    assert result(events)["state"] == "handoff"
    ctl.open_dot_conversation()
    assert opened == ["slack://channel?team=T0TEAM123&id=D0DM12345"]


def test_manual_mode_never_posts(env):
    ctl, slack, _, _, _ = env
    dest = ctl.dot_destination()
    dest.mode = "manual"
    ctl.set_pref("dot_destination", dest.to_json())
    card = card_after(ctl, ASK)
    assert ctl.dot_card_state(card) == "handoff" and slack.posts() == []


def test_without_setup_the_card_waits_and_is_sent_after_setup(tmp_path):
    ctl, slack, _, _, _ = make(tmp_path)
    card = card_after(ctl, ASK)
    assert card["status"] == "pending" and ctl.dot_card_state(card) == "" and slack.posts() == []
    with pytest.raises(ValueError, match="Settings"):
        ctl.send_dot_card(card["id"])
    ctl.edit_dot_card(card["id"], "Please add a study block on Sunday at 10.")
    ctl.setup_dot("xoxp-synthetic-token")
    settle(ctl)
    ctl.send_dot_card(card["id"])
    settle(ctl)
    assert [p["text"] for p in slack.posts()] == ["Please add a study block on Sunday at 10."]
    with pytest.raises(ValueError):
        ctl.edit_dot_card(card["id"], "changed after sending")
    ctl.shutdown()


def test_a_card_left_sending_by_a_closed_app_counts_as_unknown(env):
    ctl, _, _, _, _ = env
    card = card_after(ctl, ASK)
    proposals_mod.update_chat_proposal(ctl.conn_for(ctl.current.id), card["id"], payload={**card["payload"],
                                                                                         "state": "sending"})
    assert ctl.dot_card_state(reload(ctl, card)) == "unknown"


def test_a_dot_card_is_never_applied_and_end_session_closes_only_unsent_ones(env):
    ctl, slack, _, _, _ = env
    first = card_after(ctl, ASK)
    with pytest.raises(ValueError):
        ctl.accept_proposal(first["id"])
    slack.post_answer = {"ok": False, "error": "ratelimited"}
    ctl.client.answers = [{"answer": "Noted.", "dot": "Remind me to call the dentist on Monday.", "proposals": []}]
    say(ctl, "Remind me to call the dentist on Monday.")
    ctl.end_session()
    settle(ctl)
    statuses = {c["payload"]["text"]: c["status"] for c in dot_cards(ctl)}
    assert statuses == {WORDED: "accepted", "Remind me to call the dentist on Monday.": "dismissed"}


# ---------------------------------------------------------------- remote-assisted sessions

def remote(ctl, text):
    ctl.set_remote_provider("claude-sonnet-5-5")
    ctl.provider_status = {s.id: providers.Availability(True) for s in providers.SPECS}
    ctl.set_route("remote")
    ctl.prepare_remote(text)
    settle(ctl)
    if ctl.prepared is not None:
        ctl.approve_remote()
        settle(ctl)


def test_remote_answer_and_dot_part_are_split_and_the_dot_part_is_sent(env):
    ctl, slack, _, _, provider = env
    provider.replies = [{"answer": "That sounds like a draining week. I've sent the study block to Dot.",
                         "dot": "Please block Sunday 10:00-12:00 to study with Jordan.", "proposals": []}]
    remote(ctl, ASK)
    sent = provider.calls[-1]
    assert "APP REQUEST (from the app)" in sent and router.DOT_TASK in sent
    assert "Jordan" in sent                                                   # sent as the user wrote it
    assert ctl.client.calls == ["route"]                                      # the local model only routed
    [card] = dot_cards(ctl)
    reply = ctl.turns()[-1]
    assert card["turn_id"] == reply["id"] and reply["text"].startswith("That sounds like a draining week.")
    assert [p["text"] for p in slack.posts()] == ["Please block Sunday 10:00-12:00 to study with Jordan."]
    assert ctl.dot_card_state(reload(ctl, card)) == "sent"


def test_remote_answer_without_the_dot_part_sends_the_users_request(env):
    ctl, slack, _, _, provider = env
    provider.replies = [{"answer": "That sounds like a lot.", "dot": "", "proposals": []}]
    remote(ctl, ASK)
    [card] = dot_cards(ctl)
    assert card["payload"]["text"] == ASK and card["payload"]["from_request"] is True
    assert [p["text"] for p in slack.posts()] == [ASK]


def test_without_a_dot_part_or_a_quote_nothing_is_sent_and_a_card_says_so(env):
    ctl, slack, _, _, _ = env
    ctl._dispatch(ctl._ensure_row() and ctl.current.id, None, router.split(
        {"answer": "Okay.", "dot": "", "proposals": []}, router.Route(dot=True), {}))
    [notice] = ctl.chat_proposals()
    assert notice["kind"] == "notice" and "nothing was sent" in notice["payload"]["text"]
    assert slack.posts() == []


def test_a_remote_dot_part_the_app_did_not_ask_for_is_dropped(env):
    ctl, slack, _, _, provider = env
    ctl.client.route = {"dot": False, "goals": False}
    provider.replies = [{"answer": "Okay.", "dot": "Book me a holiday.", "proposals": []}]
    remote(ctl, "I'm thinking about my schedule.")
    assert "APP REQUEST" not in provider.calls[-1]
    assert dot_cards(ctl) == [] and slack.posts() == []


# ---------------------------------------------------------------- the card in the conversation

@pytest.fixture
def app(env):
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
    ctl, slack, events, opened, _ = env
    a = AppWindow(root, ctl)
    a.slack, a.opened = slack, opened
    yield a
    root.destroy()


def pump(app):
    settle(app.ctl)
    app.root.update()


def buttons(widget):
    from tkinter import ttk
    found = []
    for child in widget.winfo_children():
        if isinstance(child, ttk.Button):
            found.append(child)
        found += buttons(child)
    return found


def card_labels(conv):
    return [c.cget("text") for w in conv._turn_buttons for c in w.winfo_children() if c.winfo_class() == "TLabel"]


def card_buttons(conv):
    return [b.cget("text") for w in conv._turn_buttons for b in buttons(w)]


def chat(app, text):
    conv = app.conversation
    conv.input.insert("1.0", text)
    conv.send_or_stop()
    pump(app)
    return conv


def test_the_card_shows_what_was_sent(app):
    conv = chat(app, ASK)
    assert len(app.slack.posts()) == 1
    labels = card_labels(conv)
    assert WORDED in labels and any(text.startswith("✓ Sent to Dot") for text in labels)
    assert "Send to Dot" not in card_buttons(conv) and "Open in Slack" in card_buttons(conv)


def test_the_card_shows_uncertain_delivery_without_saying_sent(app):
    app.slack.post_answer = socket.timeout()
    conv = chat(app, ASK)
    labels = card_labels(conv)
    assert any(text.startswith("Delivery unknown") for text in labels)
    assert not any(text.startswith("✓ Sent") for text in labels)
    assert "Send again…" in card_buttons(conv) and "Send to Dot" not in card_buttons(conv)


def test_try_again_on_a_card_that_was_not_sent_posts_once(app):
    app.slack.post_answer = {"ok": False, "error": "ratelimited"}
    conv = chat(app, ASK)
    app.slack.post_answer = {"ok": True, "channel": "D0DM12345", "ts": "4"}
    app.slack.gate = threading.Event()
    next(b for w in conv._turn_buttons for b in buttons(w) if b.cget("text") == "Try again").invoke()
    conv._send_dot(dot_cards(app.ctl)[0]["id"])     # a second click that still lands is refused
    app.slack.gate.set()
    pump(app)
    assert len(app.slack.posts()) == 2               # the failed automatic one and this one
    assert any(text.startswith("✓ Sent to Dot") for text in card_labels(conv))


def test_manual_handoff_copies_the_text_and_opens_slack(app):
    app.slack.post_answer = {"ok": False, "error": "missing_scope"}
    conv = chat(app, ASK)
    next(b for w in conv._turn_buttons for b in buttons(w) if b.cget("text") == "Copy and open Slack").invoke()
    assert app.root.clipboard_get() == WORDED
    assert app.opened == ["slack://channel?team=T0TEAM123&id=D0DM12345"]


def test_composer_has_an_icon_mic_button_and_no_send_to_dot_button(app):
    conv = app.conversation
    assert str(conv.mic_btn.cget("compound")) == "image" and conv.mic_btn.cget("text") == "Dictate"
    assert str(app.theme.image("mic")) in str(conv.mic_btn.cget("image"))
    assert not hasattr(conv, "dot_btn")
