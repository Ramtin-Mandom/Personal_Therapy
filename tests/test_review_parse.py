import json

import pytest

from app.review_parse import (KINDS, Proposal, ReviewParseError, parse_review, proposals_from_json,
                              proposals_to_json)

USER = {"u1", "u2"}
VALID = {"u1", "u2", "a1"}


def raw(summary="We talked about the practice sheet.", proposals=()):
    return json.dumps({"summary": summary, "proposals": list(proposals)})


def p(kind="helpful_strategy", text="Opening one question helped", sources=("u2",), speaker="user"):
    return {"kind": kind, "text": text, "source_turn_ids": list(sources), "speaker": speaker}


def test_kinds():
    assert KINDS == ("pattern", "preference", "helpful_strategy", "unhelpful_strategy",
                     "next_step", "progress", "setback")


def test_parse_basic():
    summary, props = parse_review(raw(proposals=[p()]), VALID, USER)
    assert summary == "We talked about the practice sheet."
    assert len(props) == 1
    pr = props[0]
    assert isinstance(pr, Proposal)
    assert pr.kind == "helpful_strategy"
    assert pr.text == "Opening one question helped"
    assert pr.source_turn_ids == ("u2",)
    assert pr.origin == "user_statement"
    assert pr.decision == "undecided"
    assert pr.goal_id is None
    assert len(pr.id) == 32 and int(pr.id, 16) >= 0


def test_model_speaker_is_model_inference():
    _, props = parse_review(raw(proposals=[p(kind="preference", text="Prefers mornings", speaker="model")]),
                            VALID, USER)
    assert props[0].origin == "model_inference"


def test_user_claim_with_assistant_source_is_model_inference():
    # The model says the user said it, but the cited turn is the assistant's: never attribute to the user.
    _, props = parse_review(raw(proposals=[p(sources=("a1",), speaker="user")]), VALID, USER)
    assert props[0].origin == "model_inference"


def test_unknown_source_ids_are_dropped_and_proposal_without_sources_skipped():
    _, props = parse_review(raw(proposals=[p(sources=("u1", "zzz")), p(text="Other", sources=("zzz",))]),
                            VALID, USER)
    assert len(props) == 1
    assert props[0].source_turn_ids == ("u1",)


def test_invalid_kind_and_empty_text_are_skipped():
    _, props = parse_review(raw(proposals=[p(kind="diagnosis"), p(text="   "), p(text="Keep")]), VALID, USER)
    assert [x.text for x in props] == ["Keep"]


def test_duplicates_removed_case_insensitive_and_limit_eight():
    many = [p(text=f"Item {i}") for i in range(12)] + [p(text="item 0")]
    _, props = parse_review(raw(proposals=many), VALID, USER)
    assert [x.text for x in props] == [f"Item {i}" for i in range(8)]


def test_text_and_summary_are_trimmed_and_capped():
    _, props = parse_review(raw(proposals=[p(text="  " + "x" * 400 + "  ")]), VALID, USER)
    assert props[0].text == "x" * 300
    summary, _ = parse_review(raw(summary="s" * 2000), VALID, USER)
    assert summary == "s" * 1500


def test_missing_proposals_and_bad_entries():
    summary, props = parse_review('{"summary": "Only a summary"}', VALID, USER)
    assert summary == "Only a summary" and props == []
    _, props = parse_review(raw(proposals=["not a dict", 5, None, p()]), VALID, USER)
    assert len(props) == 1


def test_json_inside_code_fence_is_accepted():
    text = "```json\n" + raw(proposals=[p()]) + "\n```"
    summary, props = parse_review(text, VALID, USER)
    assert summary and len(props) == 1


def test_invalid_input_raises():
    with pytest.raises(ReviewParseError):
        parse_review("not json at all", VALID, USER)
    with pytest.raises(ReviewParseError):
        parse_review("[1, 2]", VALID, USER)
    with pytest.raises(ReviewParseError):
        parse_review('{"summary": 5}', VALID, USER)


def test_round_trip_storage():
    _, props = parse_review(raw(proposals=[p(), p(kind="next_step", text="Try ten minutes", speaker="model")]),
                            VALID, USER)
    edited = [props[0].replace(decision="approved", text="Opening one question helped yesterday"),
              props[1].replace(goal_id="g1")]
    text = proposals_to_json(edited)
    assert isinstance(json.loads(text), list)
    assert proposals_from_json(text) == edited


def test_replace_validates_decision():
    _, props = parse_review(raw(proposals=[p()]), VALID, USER)
    with pytest.raises(ValueError):
        props[0].replace(decision="maybe")


def test_context_update_from_local_review_needs_a_sent_context_label():
    text = json.dumps({"summary": "s", "proposals": [
        {"kind": "context_update", "context": "C1", "text": "Exam moved to June.", "source_turn_ids": ["a"],
         "speaker": "user"},
        {"kind": "context_update", "context": "C9", "text": "Unknown target.", "source_turn_ids": ["a"],
         "speaker": "user"}]})
    _, props = parse_review(text, {"a"}, {"a"}, contexts={"C1": {"id": "ctx-1", "version": 4}})
    assert [p.kind for p in props] == ["context_update"]
    assert props[0].payload == {"context_id": "ctx-1", "base_version": 4, "change": "append",
                                "text": "Exam moved to June.", "replaces": "", "reason": ""}
    _, none = parse_review(text, {"a"}, {"a"})            # without contexts the kind is not allowed
    assert none == []
    again = proposals_from_json(proposals_to_json(props))
    assert again == props
