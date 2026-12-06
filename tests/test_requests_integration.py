"""Requests in the chat to change goals, milestones and contexts, through the controller: temporary storage,
a scripted local model and a fake remote provider. Synthetic text only; nothing leaves the test process."""
import json
import re
import time

import pytest

from app import intent, prompts, providers, redaction
from app.controller import Controller
from app.domain import Feeling

pytestmark = pytest.mark.integration


class Local:
    """Local model stand-in: scripted answers for the request pipeline, an identity redaction, plain replies."""

    def __init__(self):
        self.classify = {"requests": []}
        self.drafts = []
        self.calls = []

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        system = messages[0]["content"]
        self.calls.append(system[:40])
        if system == intent.CLASSIFY_SYSTEM:
            return json.dumps(self.classify), 5
        if system == intent.DRAFT_SYSTEM:
            return json.dumps(self.drafts.pop(0)), 5
        if system == redaction.REDACT_SYSTEM:
            req = json.loads(messages[1]["content"])
            return json.dumps({"segments": req["segments"], "entities": []}), 5
        if json_schema is prompts.REVIEW_SCHEMA:
            return json.dumps({"summary": "You talked about goals.", "proposals": []}), 5
        self.last_reply_messages = messages
        return "A local reply.", 5


class Provider:
    def __init__(self):
        self.replies, self.calls, self.made = [], [], set()

    def check(self):
        return providers.Availability(True, "", "fake")

    def send(self, *, conversation_id, create, prompt, system, schema, cwd, token, timeout=300, on_conversation=None):
        self.calls.append(prompt)
        self.made.add(conversation_id)
        reply = self.replies.pop(0) if self.replies else {"reply": "Okay.", "proposals": []}
        return providers.RemoteResult(reply(prompt) if callable(reply) else reply, conversation_id)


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
    local, provider = Local(), Provider()
    ctl = Controller(str(tmp_path), client=local, adapters=lambda pid: provider)
    ctl.set_remote_provider("claude-sonnet-5-5")
    ctl.provider_status = {s.id: providers.Availability(True) for s in providers.SPECS}
    study = ctl.create_context("Study", "Second year.")
    exam = ctl.add_goal("Pass the statistics exam", [study],
                        milestones=[{"title": "Book the exam", "criteria": "Confirmation email"},
                                    {"title": "Do a mock test"}])
    run = ctl.add_goal("Run a 5k", [study], milestones=[{"title": "Buy running shoes"}])
    read = ctl.add_goal("Read more novels", [study])
    ctl.select_context(study)
    ctl.set_settings(feeling=Feeling.READY)
    yield ctl, local, provider, {"study": study, "exam": exam, "run": run, "read": read}
    ctl.shutdown()


def req(intent_name, target="", title="", text=""):
    return {"requests": [{"intent": intent_name, "target": target, "title": title, "text": text}]}


def say(ctl, text):
    ctl.send(text)
    settle(ctl)


def cards(ctl):
    return ctl.chat_proposals()


# ---------------------------------------------------------------- local sessions

def test_unrelated_message_never_reaches_the_request_step(env):
    ctl, local, _, _ = env
    say(ctl, "I feel a bit flat today.")
    assert intent.CLASSIFY_SYSTEM[:40] not in local.calls and cards(ctl) == []


def test_finishing_a_milestone(env):
    ctl, local, _, ids = env
    local.classify = req("milestone_met", "M1")
    say(ctl, "I booked the exam this morning!")
    [card] = cards(ctl)
    user_turn = next(t["id"] for t in ctl.turns() if t["role"] == "user")
    assert card["kind"] == "milestone_status" and card["turn_id"] == user_turn
    assert any("mark a milestone as met (Book the exam)" in m["content"] for m in local.last_reply_messages
               if m["role"] == "system")
    ctl.accept_proposal(card["id"])
    assert ctl.goal_progress(ids["exam"])["label"] == "1 of 2 milestones met"
    # saying it again: the app checks and says it is already met
    local.classify = req("milestone_met", "M1")
    say(ctl, "I booked the exam, did I tell you?")
    [notice] = cards(ctl)
    assert notice["kind"] == "notice" and "already marked met" in notice["payload"]["text"]
    ctl.acknowledge(notice["id"])
    assert cards(ctl) == []


def test_changing_a_goal_is_drafted_locally_and_applied(env):
    ctl, local, _, ids = env
    local.classify = req("goal_change", "G2", text="make it a 10k")
    local.drafts = [{"kind": "goal_update", "target": "G2", "title": "Run a 10k", "outcome": "", "contexts": [],
                     "milestones": [{"target": "", "title": "Run 8k", "criteria": "Logged once"}], "remove": [],
                     "reason": ""}]
    say(ctl, "Can you change my running goal to a 10k?")
    [card] = cards(ctl)
    info = ctl.describe_proposal(card)
    assert info["detail"].splitlines() == ["Title: Run a 5k → Run a 10k", "Add milestone: Run 8k (done when: Logged once)"]
    ctl.accept_proposal(card["id"])
    assert ctl.goal(ids["run"])["text"] == "Run a 10k"
    assert [m["title"] for m in ctl.milestones(ids["run"])] == ["Buy running shoes", "Run 8k"]


def test_delete_pause_and_complete(env):
    ctl, local, _, ids = env
    local.classify = req("goal_delete", "G3")
    say(ctl, "Please delete my reading goal.")
    [card] = cards(ctl)
    assert card["kind"] == "goal_delete" and "Deletes the goal" in ctl.describe_proposal(card)["detail"]
    ctl.accept_proposal(card["id"])
    assert ctl.goal(ids["read"]) is None

    local.classify = req("goal_pause", "G2")
    say(ctl, "Pause the running goal for a while.")
    ctl.accept_proposal(cards(ctl)[0]["id"])
    assert ctl.goal(ids["run"])["status"] == "paused"

    local.classify = req("goal_complete", "G1")
    say(ctl, "Mark the statistics exam goal as complete.")
    [notice] = cards(ctl)
    assert notice["kind"] == "notice" and "Book the exam; Do a mock test" in notice["payload"]["text"]
    ctl.acknowledge(notice["id"])
    for m in ctl.milestones(ids["exam"]):
        ctl.set_milestone_status(m["id"], "met")
    say(ctl, "Mark the statistics exam goal as complete.")
    ctl.accept_proposal(cards(ctl)[0]["id"])
    assert [a["id"] for a in ctl.achievements()] == [ids["exam"]]


def test_an_unclear_target_asks_the_user_to_choose(env):
    ctl, local, _, ids = env
    local.classify = req("goal_pause")
    say(ctl, "I want to pause a goal.")
    [choice] = cards(ctl)
    assert choice["kind"] == "choose"
    assert {o["name"] for o in choice["payload"]["options"]} == {"Read more novels", "Run a 5k",
                                                                 "Pass the statistics exam"}
    assert ctl.choose_option(choice["id"], ids["run"]) == {"drafting": False}
    [card] = cards(ctl)
    assert card["kind"] == "goal_status" and card["payload"] == {"goal_id": ids["run"], "status": "paused",
                                                                 "reason": "You asked for this."}
    with pytest.raises(ValueError):
        ctl.choose_option(choice["id"], ids["run"])               # a choice is made once


def test_choice_that_needs_a_draft(env):
    ctl, local, _, ids = env
    local.classify = req("goal_change")
    say(ctl, "I want to change a goal so it's more realistic.")
    [choice] = cards(ctl)
    local.drafts = [{"kind": "goal_update", "target": "G1", "title": "", "outcome": "Pass with a C or better",
                     "contexts": [], "milestones": [], "remove": [], "reason": ""}]
    assert ctl.choose_option(choice["id"], ids["exam"]) == {"drafting": True}
    settle(ctl)
    [card] = cards(ctl)
    assert card["kind"] == "goal_update" and card["payload"]["outcome"] == "Pass with a C or better"


def test_model_down_still_handles_a_clearly_named_request(env):
    ctl, local, _, ids = env
    local.classify = "this is not json"
    say(ctl, "I booked the exam!")
    [card] = cards(ctl)
    assert card["kind"] == "milestone_status"


def test_notices_and_choices_are_not_carried_into_the_review(env):
    ctl, local, _, _ = env
    local.classify = req("goal_pause")
    say(ctl, "pause a goal")
    local.classify = req("goal_change", "G2")
    local.drafts = [{"kind": "goal_update", "target": "G2", "title": "Run a 10k", "outcome": "", "contexts": [],
                     "milestones": [], "remove": [], "reason": ""}]
    say(ctl, "change my running goal to a 10k")
    ctl.end_session()
    settle(ctl)
    kinds = [p.kind for p in ctl.review_draft()["proposals"]]
    assert kinds == ["goal_update"]                    # the open choice was closed; the change waits in the review


# ---------------------------------------------------------------- remote-assisted sessions

def remote(ctl, text):
    ctl.set_route("remote")
    ctl.prepare_remote(text)
    settle(ctl)
    if ctl.prepared is not None:
        ctl.approve_remote()
        settle(ctl)


def proposal(**kw):
    base = {"kind": "", "target": "", "change": "", "text": "", "replaces": "", "title": "", "outcome": "",
            "contexts": [], "milestones": [], "remove": [], "status": "", "note_kind": "", "reason": "Asked"}
    return base | kw


def test_remote_drafts_a_goal_change_the_local_model_recognised(env):
    ctl, local, provider, ids = env
    local.classify = req("goal_change", "G2", text="make it a 10k")       # G2 in the local catalog

    def answer(prompt):           # the provider uses the label the app request names (its own numbering)
        lab = re.search(r"goal_update proposal with target (G\d+)", prompt).group(1)
        assert f"{lab} Run a 5k" in prompt
        return {"reply": "A 10k, nice.", "proposals": [
            proposal(kind="goal_update", target=lab, title="Run a 10k"),
            proposal(kind="goal_update", target=lab, title="Run a marathon")]}       # one change only
    provider.replies = [answer]
    remote(ctl, "Can you change my running goal to a 10k?")
    sent = provider.calls[-1]
    assert "APP REQUEST (from the app)" in sent
    assert "make it a 10k" not in sent.split("<<DATA")[0]        # no user words in the app's own part
    assert intent.DRAFT_SYSTEM[:40] not in local.calls          # drafted remotely, not locally
    [card] = cards(ctl)
    assert card["kind"] == "goal_update" and card["payload"]["title"] == "Run a 10k"
    assert card["payload"]["goal_id"] == ids["run"]
    ctl.accept_proposal(card["id"])
    assert ctl.goal(ids["run"])["text"] == "Run a 10k"


def test_remote_reply_without_the_requested_change_gets_a_fallback(env):
    ctl, local, provider, _ = env
    local.classify = req("goal_add", title="Learn to swim")
    provider.replies = [{"reply": "Swimming sounds lovely.", "proposals": []}]
    remote(ctl, "Add a goal to learn to swim.")
    [notice] = cards(ctl)
    assert notice["kind"] == "notice" and "didn't include the change" in notice["payload"]["text"]


def test_remote_does_not_repeat_what_the_app_handled(env):
    ctl, local, provider, ids = env
    local.classify = req("milestone_met", "M1")
    provider.replies = [{"reply": "Well done!", "proposals": [proposal(kind="milestone_status", target="M1",
                                                                         status="met")]}]
    remote(ctl, "I booked the statistics exam!")
    assert "do not propose: milestone_status for M1" in provider.calls[-1]
    [card] = cards(ctl)
    assert card["kind"] == "milestone_status" and card["payload"]["reason"] == "You asked for this."


def test_unclear_milestone_is_left_to_the_remote_provider_first(env):
    ctl, local, provider, ids = env
    local.classify = {"requests": [{"intent": "milestone_met", "target": "", "title": "", "text": ""}]}
    provider.replies = [{"reply": "Nice!", "proposals": [proposal(kind="milestone_status", target="M2",
                                                                  status="met")]}]
    remote(ctl, "I finished one of the exam milestones today")
    assert "couldn't tell which" in provider.calls[-1]
    [card] = cards(ctl)
    mock = next(m for m in ctl.milestones(ids["exam"]) if m["title"] == "Do a mock test")
    assert card["kind"] == "milestone_status" and card["payload"]["milestone_id"] == mock["id"]
    # when the provider can't tell either, the user gets the choice
    provider.replies = [{"reply": "Which one?", "proposals": []}]
    remote(ctl, "I finished one of the exam milestones today")
    choice = [c for c in cards(ctl) if c["kind"] == "choose"]
    assert len(choice) == 1 and {o["name"] for o in choice[0]["payload"]["options"]} >= {"Book the exam"}
