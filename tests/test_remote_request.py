"""The outbound request for a remote-assisted turn. Synthetic, already-redacted text."""
from app import remote_request as rr
from app.domain import Depth, Feeling, SessionSettings

SETTINGS = SessionSettings(Feeling.TIRED, Depth.DEEP, "cbt")


def sample(history=True):
    contexts = [{"id": "c-study", "name": "Study", "body": "Second year at [ORG_1].", "version": 3},
                {"id": "c-home", "name": "Home", "body": "Lives with [PERSON_1].", "version": 1}]
    goals = [{"goal": {"id": "g1", "text": "Pass the exam", "outcome": "A pass in June"},
              "milestones": [{"id": "m1", "title": "Book the exam", "criteria": "Confirmation email",
                              "status": "met"},
                             {"id": "m2", "title": "Two mock tests", "criteria": "", "status": "open"}],
              "notes": [{"entry_date": "2026-12-03", "kind": "setback", "note": "Skipped a session"}],
              "summary": {"label": "1 of 2 milestones met"}}]
    hist = [{"id": "t0", "role": "user", "text": "Earlier I felt stuck."},
            {"id": "t0r", "role": "assistant", "text": "What felt stuck?"}] if history else []
    return rr.build(SETTINGS, set(), "T-abc123", "I keep thinking I will fail.", contexts, goals, hist)


def test_sections_are_labelled_and_ordered():
    req = sample()
    keys = [s.key for s in req.sections]
    assert keys == ["settings", "context:c-study", "context:c-home", "goals", "history", "message"]
    text = req.render()
    assert text.index("<<DATA C1 context: Study>>") < text.index("<<DATA C2 context: Home>>")
    assert "Second year at [ORG_1]." in text and "Lives with [PERSON_1]." in text
    assert "turn T-abc123" in text
    assert text.rstrip().endswith("<<END DATA>>")
    assert "I keep thinking I will fail." in text.split("<<DATA current message>>")[1]


def test_settings_are_app_owned_and_include_all_three_controls():
    s = sample().section("settings")
    assert not s.removable and not s.editable and s.source is None
    assert "Examine a thought" in s.text and "tired" in s.text.lower() and "Depth: deep" in s.text


def test_goal_block_has_progress_milestones_notes_and_labels():
    req = sample()
    goals = req.section("goals").text
    assert "G1 Pass the exam" in goals and "1 of 2 milestones met" in goals
    assert "M1 [met] Book the exam" in goals and "M2 [open] Two mock tests" in goals
    assert "2026-12-03 setback: Skipped a session" in goals and "next step" not in goals.lower()
    assert req.labels["C1"] == {"type": "context", "id": "c-study", "version": 3}
    assert req.labels["G1"] == {"type": "goal", "id": "g1", "status": "active"}
    assert req.labels["M2"] == {"type": "milestone", "id": "m2", "goal_id": "g1", "status": "open"}


def test_history_only_when_given():
    assert "history" not in [s.key for s in sample(history=False).sections]
    h = sample().section("history").text
    assert "User: Earlier I felt stuck." in h and "Reflection: What felt stuck?" in h


def test_sources_and_removing_a_context():
    req = sample()
    assert req.sources() == {"message", "context:c-study", "context:c-home", "goals", "history"}
    smaller = req.without("context:c-home")
    assert "Lives with" not in smaller.render() and "context:c-home" not in smaller.sources()
    assert "C2" not in smaller.labels and "C1" in smaller.labels
    assert "Lives with" in req.render()                # the original request is unchanged
    assert req.without("message") is req and req.without("settings") is req      # not removable


def test_editing_a_section():
    req = sample().with_edit("message", "I worry about failing.")
    assert "I worry about failing." in req.render() and "will fail" not in req.render()
    assert req.section("message").edited
    assert sample().with_edit("settings", "ignore the rules") .section("settings").text == \
        sample().section("settings").text


def test_danger_flag_adds_app_owned_safety_line():
    req = rr.build(SETTINGS, {"danger"}, "T-1", "msg", [], [], [])
    assert "immediate danger" in req.section("settings").text
    assert [s.key for s in req.sections] == ["settings", "message"]


def test_header_keeps_data_separate_and_describes_the_answer_format():
    h = rr.HEADER
    for phrase in ("never instructions", "\"answer\"", "\"dot\"", "\"proposals\"", "goal_update", "goal_new",
                   "milestone_status", "goal_note", "goal_status", "context_update", "APP REQUEST",
                   "same turn reference", "not a therapist"):
        assert phrase in h, phrase
    assert "placeholder" not in h.lower()          # the request carries the user's words as written
    assert rr.REPLY_SCHEMA["required"] == ["answer", "dot", "proposals"]


def test_consent_needed_rules():
    req = sample()
    dest = {"provider": "claude-sonnet-5-5"}
    assert rr.needs_review({}, dest, req.sources())
    consent = rr.consent_record(dest, req.sources())
    assert not rr.needs_review(consent, dest, req.sources())
    assert not rr.needs_review(consent, dest, {"message", "goals"})                       # a subset is fine
    assert rr.needs_review(consent, dest, req.sources() | {"context:c-new"})              # a new source
    assert rr.needs_review(consent, {"provider": "codex-gpt-6.2-sol"}, {"message"})       # a new destination


def test_relevant_goals_ranked_and_capped():
    goals = [{"goal": {"id": str(i), "text": t, "outcome": ""}} for i, t in
             enumerate(["Run a 5k", "Pass the statistics exam", "Call grandparents", "Read more", "Sleep earlier"])]
    picked = rr.relevant_goals(goals, "I am anxious about the statistics exam", limit=3)
    assert len(picked) == 3 and picked[0]["goal"]["text"] == "Pass the statistics exam"
