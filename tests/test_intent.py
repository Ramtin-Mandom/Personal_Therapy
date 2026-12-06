"""The request pipeline (app/intent.py): gate, rules, resolution, checks and drafting. The local model is
faked; all names and text are synthetic."""
import json

import pytest

from app import intent
from app.ollama_client import CancelToken, Cancelled, ModelError

GOALS = [
    {"goal": {"id": "g-exam", "text": "Pass the statistics exam", "status": "active", "outcome": ""},
     "milestones": [{"id": "m-book", "title": "Book the exam", "criteria": "Confirmation email", "status": "open"},
                    {"id": "m-mock", "title": "Do a mock test", "criteria": "", "status": "met"}]},
    {"goal": {"id": "g-run", "text": "Run a 5k", "status": "active", "outcome": "Finish without walking"},
     "milestones": [{"id": "m-shoes", "title": "Buy running shoes", "criteria": "", "status": "open"}]},
    {"goal": {"id": "g-read", "text": "Read more novels", "status": "paused", "outcome": ""}, "milestones": []},
]
CONTEXTS = [{"id": "c-study", "name": "Study", "version": 3}]
CAT = intent.build_catalog(GOALS, CONTEXTS)
BY_ID = {g["goal"]["id"]: g for g in GOALS}


class FakeLocal:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, model, messages, num_predict, token, **kw):
        self.calls.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return (reply if isinstance(reply, str) else json.dumps(reply)), 5


def requests(*items):
    return {"requests": [dict({"target": "", "title": "", "text": ""}, **i) for i in items]}


def run(message, *replies, **kw):
    local = FakeLocal(*replies)
    plan = intent.Pipeline(local, "m").run(message, CAT, BY_ID, token=CancelToken(), **kw)
    return plan, local


# ---------------------------------------------------------------- catalog, gate, matching

def test_catalog_numbers_goals_milestones_and_contexts():
    assert CAT.labels["G1"] == {"type": "goal", "id": "g-exam", "status": "active"}
    assert CAT.labels["M2"] == {"type": "milestone", "id": "m-mock", "goal_id": "g-exam", "status": "met"}
    assert CAT.labels["M3"]["goal_id"] == "g-run" and CAT.labels["C1"]["version"] == 3
    assert "  M1 milestone of G1 [open]: Book the exam (done when: Confirmation email)" in CAT.lines


@pytest.mark.parametrize("message, expected", [
    ("Can you change that goal?", True),
    ("I booked the exam this morning", True),          # names a milestone
    ("I bought new running shoes!", True),
    ("I feel tired and a bit flat today", False),
    ("Let's pause here for now", False),
])
def test_gate(message, expected):
    assert intent.gate(message, CAT) is expected


def test_match_score_stems_simple_endings():
    assert intent.match_score("I booked the exam", "Book the exam") == 1.0
    assert intent.match_score("bought shoes", "Buy running shoes") == pytest.approx(1 / 3)   # "bought" isn't "buy"
    assert intent.match_score("went running", "Run a 5k") == 0.5          # "5k" counts, "a" doesn't
    assert intent.match_score("the 5k one", "Run a 5k") == 0.5
    assert intent.match_score("anything", "") == 0.0


# ---------------------------------------------------------------- rules

@pytest.mark.parametrize("message, expected", [
    ("I booked the exam!", [("milestone_met", "M1")]),
    ("Please delete my reading goal", [("goal_delete", "G3")]),
    ("pause the running goal for now", [("goal_pause", "G2")]),
    ("Let's pause here, I'm tired", []),
    ("I'm not done with that yet", []),                      # no milestone named
    ("The mock test is not actually done", [("milestone_reopen", "M2")]),
    ("I finished the statistics exam goal", [("goal_complete", "G1")]),
])
def test_rules(message, expected):
    assert [(r.intent, r.target) for r in intent.rule_requests(message, CAT)] == expected


# ---------------------------------------------------------------- resolve

def test_resolve_trusts_a_reference_when_nothing_else_matches_better():
    r = intent.Request("goal_change", "G2")
    assert intent.resolve(r, "can we change that one to a 10k?", CAT) == ("G2", None)


def test_resolve_asks_when_the_named_item_contradicts_the_label():
    r = intent.Request("goal_delete", "G2")
    label, options = intent.resolve(r, "delete the novels goal", CAT)
    assert label is None and options == ["G2", "G3"]


def test_resolve_without_a_label_uses_a_single_strong_match_or_asks():
    assert intent.resolve(intent.Request("milestone_met"), "booked the exam", CAT) == ("M1", None)
    label, options = intent.resolve(intent.Request("goal_pause"), "pause a goal", CAT)
    assert label is None and options == ["G1", "G2", "G3"]


def test_a_milestone_is_named_by_its_own_words_not_its_goals():
    # "exam" is part of the goal's name, so it doesn't point at "Book the exam"; "booked" does
    assert CAT.score("M1", "I finished one of the exam milestones") == 0.0
    assert CAT.score("M1", "I booked it") == 1.0
    label, options = intent.resolve(intent.Request("milestone_met"), "I finished one of the exam milestones", CAT)
    assert label is None and len(options) == 3


def test_the_only_partial_match_settles_the_target():
    assert intent.resolve(intent.Request("goal_delete"), "delete my reading goal", CAT) == ("G3", None)


def test_resolve_wrong_label_type_is_ignored():
    assert intent.resolve(intent.Request("milestone_met", "G1"), "booked the exam", CAT) == ("M1", None)


# ---------------------------------------------------------------- checks

def test_already_met_milestone_is_a_notice():
    card, draft = intent.check(intent.Request("milestone_met"), "M2", CAT, BY_ID)
    assert card["kind"] == "notice" and "already marked met" in card["payload"]["text"] and not draft


def test_completing_with_open_milestones_is_a_notice_listing_them():
    card, _ = intent.check(intent.Request("goal_complete"), "G1", CAT, BY_ID)
    assert card["kind"] == "notice" and "Book the exam" in card["payload"]["text"]
    card, _ = intent.check(intent.Request("goal_complete"), "G3", CAT, BY_ID)
    assert "no milestones" in card["payload"]["text"]


def test_status_changes_and_their_no_op():
    card, _ = intent.check(intent.Request("goal_pause"), "G2", CAT, BY_ID)
    assert card == {"kind": "goal_status", "payload": {"goal_id": "g-run", "status": "paused",
                                                       "reason": "You asked for this."}}
    card, _ = intent.check(intent.Request("goal_pause"), "G3", CAT, BY_ID)
    assert card["kind"] == "notice"
    card, _ = intent.check(intent.Request("goal_resume"), "G3", CAT, BY_ID)
    assert card["payload"]["status"] == "active"


def test_milestone_requests_become_goal_updates():
    card, _ = intent.check(intent.Request("milestone_remove"), "M3", CAT, BY_ID)
    assert card["kind"] == "goal_update" and card["payload"]["goal_id"] == "g-run"
    assert card["payload"]["remove"] == ["m-shoes"]
    card, _ = intent.check(intent.Request("milestone_add", title="Run 3k"), "G2", CAT, BY_ID)
    assert card["payload"]["add"] == [{"title": "Run 3k", "criteria": ""}]
    assert intent.check(intent.Request("milestone_add"), "G2", CAT, BY_ID) == (None, True)   # needs a draft


def test_context_add_uses_the_context_version():
    card, _ = intent.check(intent.Request("context_add", text="Exam moved to June."), "C1", CAT, BY_ID)
    assert card["kind"] == "context_update" and card["payload"]["base_version"] == 3


# ---------------------------------------------------------------- the whole pipeline

def test_model_request_becomes_a_card_and_a_reply_note():
    plan, local = run("I booked the exam!", requests({"intent": "milestone_met", "target": "M1"}))
    assert [c["kind"] for c in plan.cards] == ["milestone_status"]
    assert plan.cards[0]["payload"]["milestone_id"] == "m-book"
    assert plan.handled == [("milestone_status", "m-book")]
    assert "mark a milestone as met (Book the exam)" in plan.reply_note()
    assert "<<I booked the exam!>>" in local.calls[0][1]["content"]       # the message is marked as data


def test_model_failure_falls_back_to_rules():
    plan, _ = run("I booked the exam!", ModelError("unavailable"))
    assert [c["kind"] for c in plan.cards] == ["milestone_status"]
    plan, _ = run("I booked the exam!", "not json at all")
    assert [c["kind"] for c in plan.cards] == ["milestone_status"]


def test_rules_add_an_explicit_command_the_model_missed():
    plan, _ = run("Note on my running goal: ran 3 km without stopping", requests())
    assert [c["kind"] for c in plan.cards] == ["goal_note"]
    assert plan.cards[0]["payload"]["text"] == "ran 3 km without stopping"


def test_rules_never_overrule_the_model_on_a_milestone_report():
    plan, _ = run("My sister booked a trip", requests())       # "booked" also fits "Book the exam"
    assert plan.cards == []


def test_unknown_intents_and_labels_are_dropped():
    plan, _ = run("hello goal", requests({"intent": "launch_rocket", "target": "G1"},
                                         {"intent": "goal_delete", "target": "G9"}))
    # goal_delete with an unknown label and no named goal: the user is asked which goal
    assert [c["kind"] for c in plan.cards] == ["choose"]
    assert [o["id"] for o in plan.cards[0]["payload"]["options"]] == ["g-exam", "g-run", "g-read"]


def test_goal_change_is_drafted_locally_and_validated():
    draft = {"kind": "goal_update", "target": "G2", "title": "Run a 10k", "outcome": "", "contexts": [],
             "milestones": [{"target": "", "title": "Run 8k", "criteria": "Logged once"}], "remove": [],
             "reason": ""}
    plan, local = run("change my running goal to a 10k",
                      requests({"intent": "goal_change", "target": "G2", "text": "make it a 10k"}), draft)
    [card] = plan.cards
    assert card["kind"] == "goal_update" and card["payload"]["title"] == "Run a 10k"
    assert card["payload"]["add"] == [{"title": "Run 8k", "criteria": "Logged once"}]
    assert 'target "G2"' in local.calls[1][1]["content"]


def test_draft_restating_what_is_stored_is_trimmed_to_the_real_change():
    draft = {"kind": "goal_update", "target": "G1", "title": "Pass the statistics exam", "outcome": "Pass with a B",
             "contexts": [], "remove": [], "reason": "",
             "milestones": [{"target": "M1", "title": "Book the exam", "criteria": "Confirmation email"},
                            {"target": "", "title": "Do a mock test", "criteria": ""},          # already there
                            {"target": "", "title": "Review chapter 4", "criteria": ""}]}
    plan, _ = run("change the exam goal's outcome to passing with a B",
                  requests({"intent": "goal_change", "target": "G1"}), draft)
    [card] = plan.cards
    assert card["payload"]["title"] == "" and card["payload"]["outcome"] == "Pass with a B"
    assert card["payload"]["edit"] == [] and card["payload"]["add"] == [{"title": "Review chapter 4", "criteria": ""}]


def test_unusable_draft_becomes_a_notice():
    plan, _ = run("change my running goal", requests({"intent": "goal_change", "target": "G2"}),
                  {"kind": "goal_update", "target": "G2"})           # changes nothing
    assert [c["kind"] for c in plan.cards] == ["notice"]


def test_drafts_can_be_left_for_the_remote_provider():
    plan, local = run("change my running goal to a 10k", requests({"intent": "goal_change", "target": "G2"}),
                      draft_here=lambda r, target_id: False)
    assert plan.cards == [] and [(r.intent, tid) for r, tid, _ in plan.drafts] == [("goal_change", "g-run")]
    assert len(local.calls) == 1                                       # no local draft call


def test_new_goal_gets_the_session_contexts_by_default():
    draft = {"kind": "goal_new", "title": "Learn to swim", "outcome": "", "contexts": [],
             "milestones": [{"target": "", "title": "Book a lesson", "criteria": "Booked"}], "remove": []}
    plan, _ = run("add a goal to learn to swim", requests({"intent": "goal_add", "title": "Learn to swim"}), draft,
                  context_labels=("C1",))
    assert plan.cards[0]["kind"] == "goal_new" and plan.cards[0]["payload"]["context_ids"] == ["c-study"]


def test_cancel_propagates():
    with pytest.raises(Cancelled):
        run("I booked the exam", Cancelled())
