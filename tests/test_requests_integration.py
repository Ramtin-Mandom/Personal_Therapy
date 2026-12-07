"""Requests in a local chat to change goals, milestones and contexts, through the controller: the local model
routes the message, answers in the router's format, and the app turns the proposals into cards. Temporary
storage and a scripted local model; synthetic text only."""
import json
import time

import pytest

from app import router, session_commit
from app.controller import Controller
from app.domain import Feeling

pytestmark = pytest.mark.integration


def quoted(route, messages):
    """A scripted route as the real router answers: True becomes the user's whole message as the quote."""
    message = messages[1]["content"].rsplit("<<", 1)[1].rsplit(">>", 1)[0]
    return json.dumps({k: (message if v is True else (v or "")) for k, v in route.items()})


class Local:
    """Local model stand-in: a scripted route, scripted routed answers (router format) and plain replies."""

    def __init__(self):
        self.route = {"dot": False, "goals": False}
        self.answers = []          # routed answers, in order: dicts, or raw text
        self.calls = []            # "route", "routed" or "plain" per call
        self.routed_messages = None

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        if messages[0]["content"] == router.ROUTE_SYSTEM:
            self.calls.append("route")
            return quoted(self.route, messages), 5
        if json_schema is session_commit.COMMIT_SCHEMA:
            return json.dumps({"summary": "You talked about goals.", "contexts": [], "goals": []}), 5
        if json_schema is router.OUTPUT_SCHEMA:
            self.calls.append("routed")
            self.routed_messages = messages
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return (answer if isinstance(answer, str) else json.dumps(answer)), 5
        self.calls.append("plain")
        return "A local reply.", 5


def settle(ctl, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        ctl.jobs.drain()
        if ctl.jobs.pending == 0:
            ctl.jobs.drain()
            return
        time.sleep(0.01)
    raise AssertionError("background work did not finish")


@pytest.fixture
def env(tmp_path):
    local = Local()
    ctl = Controller(str(tmp_path), client=local)
    study = ctl.create_context("Study", "Second year.")
    exam = ctl.add_goal("Pass the statistics exam", [study],
                        milestones=[{"title": "Book the exam", "criteria": "Confirmation email"},
                                    {"title": "Do a mock test"}])
    run = ctl.add_goal("Run a 5k", [study], milestones=[{"title": "Buy running shoes"}])
    read = ctl.add_goal("Read more novels", [study])
    ctl.select_context(study)
    ctl.set_settings(feeling=Feeling.READY)
    yield ctl, local, {"study": study, "exam": exam, "run": run, "read": read}
    ctl.shutdown()


def blank(**kw):
    base = {"kind": "", "target": "", "change": "", "text": "", "replaces": "", "title": "", "outcome": "",
            "contexts": [], "milestones": [], "remove": [], "status": "", "note_kind": "", "reason": "Asked"}
    return base | kw


def answer(text="Okay.", dot="", proposals=()):
    return {"answer": text, "dot": dot, "proposals": list(proposals)}


def say(ctl, text):
    ctl.send(text)
    settle(ctl)


def cards(ctl):
    return ctl.chat_proposals()


def test_plain_talk_gets_a_plain_answer_without_a_routing_call(env):
    ctl, local, _ = env
    say(ctl, "I feel a bit flat today.")
    assert local.calls == ["plain"] and cards(ctl) == []


def test_a_routed_answer_is_split_into_the_reply_and_cards(env):
    ctl, local, ids = env
    local.route = {"dot": False, "goals": True}
    local.answers = [answer("Well done on booking it.", proposals=[blank(kind="milestone_status", target="M1",
                                                                         status="met")])]
    say(ctl, "I booked the exam this morning!")
    assert local.calls == ["route", "routed"]
    task = local.routed_messages[-1]["content"]
    assert router.GOALS_TASK in task and router.FORMAT in task and "M1 milestone of G1 [open]: Book the exam" in task
    assert ctl.turns()[-1]["text"] == "Well done on booking it."           # only the answer is the reply
    [card] = cards(ctl)
    assert card["kind"] == "milestone_status" and card["turn_id"] == ctl.turns()[-1]["id"]
    ctl.accept_proposal(card["id"])
    assert ctl.goal_progress(ids["exam"])["label"] == "1 of 2 milestones met"


def test_goal_actions_the_user_asked_for(env):
    ctl, local, ids = env
    local.route = {"dot": False, "goals": True}
    local.answers = [answer(proposals=[blank(kind="goal_delete", target="G3")]),
                     answer(proposals=[blank(kind="goal_status", target="G2", status="paused")]),
                     answer(proposals=[blank(kind="goal_update", target="G2", title="Run a 10k",
                                             milestones=[{"target": "", "title": "Run 8k", "criteria": "Logged once"}])])]
    say(ctl, "Please delete my reading goal.")
    [card] = cards(ctl)
    assert card["kind"] == "goal_delete" and "Deletes the goal" in ctl.describe_proposal(card)["detail"]
    ctl.accept_proposal(card["id"])
    assert ctl.goal(ids["read"]) is None
    say(ctl, "Pause the running goal for a while.")
    ctl.accept_proposal(cards(ctl)[0]["id"])
    assert ctl.goal(ids["run"])["status"] == "paused"
    say(ctl, "Change my running goal to a 10k.")
    [card] = cards(ctl)
    assert ctl.describe_proposal(card)["detail"].splitlines() == [
        "Title: Run a 5k → Run a 10k", "Add milestone: Run 8k (done when: Logged once)"]
    ctl.accept_proposal(card["id"])
    assert ctl.goal(ids["run"])["text"] == "Run a 10k"


def test_an_answer_without_the_change_gets_a_notice(env):
    ctl, local, _ = env
    local.route = {"dot": False, "goals": True}
    local.answers = [answer("Tell me more about that goal.")]
    say(ctl, "I want to change a goal.")
    [notice] = cards(ctl)
    assert notice["kind"] == "notice" and "didn't include the change" in notice["payload"]["text"]
    ctl.acknowledge(notice["id"])
    assert cards(ctl) == []


def test_an_answer_in_the_wrong_format_falls_back_to_a_plain_answer(env):
    ctl, local, _ = env
    local.route = {"dot": False, "goals": True}
    local.answers = ["Sure, I paused it."]                      # not the router's format
    say(ctl, "Pause my running goal.")
    assert local.calls == ["route", "routed", "plain"]
    assert [t["role"] for t in ctl.turns()] == ["user", "assistant"]
    assert ctl.turns()[-1]["text"] == "A local reply."
    [notice] = cards(ctl)
    assert notice["kind"] == "notice" and "didn't include the change" in notice["payload"]["text"]


def test_a_failed_reply_is_routed_again_on_retry(env):
    ctl, local, _ = env
    local.route = {"dot": False, "goals": True}
    local.answers = [RuntimeError("runner crashed"),
                     answer(proposals=[blank(kind="goal_status", target="G2", status="paused")])]
    say(ctl, "Pause my running goal.")
    user = ctl.turns()[-1]
    assert user["role"] == "user" and user["delivery"] == "unanswered" and cards(ctl) == []
    ctl.retry(user["id"])
    settle(ctl)
    assert [t["role"] for t in ctl.turns()] == ["user", "assistant"]
    assert [c["kind"] for c in cards(ctl)] == ["goal_status"]             # made once, with the answer
    assert local.calls == ["route", "routed", "route", "routed"]


def test_end_session_closes_open_cards_without_applying_them(env):
    ctl, local, ids = env
    local.route = {"dot": False, "goals": True}
    local.answers = [answer(), answer(proposals=[blank(kind="goal_update", target="G2", title="Run a 10k")])]
    say(ctl, "pause a goal")
    say(ctl, "change my running goal to a 10k")
    ctl.end_session()
    settle(ctl)
    # the notice is just closed; the unconfirmed change is listed, not applied
    assert ctl.last_commit()["record"]["unconfirmed"] == ["goal_update"]
    assert ctl.chat_proposals() == [] and ctl.goal(ids["run"])["text"] == "Run a 5k"
