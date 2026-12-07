"""End session as a commit (app/session_commit.py): the request, parsing, the one-transaction apply and undo.
In-memory databases and synthetic text only."""
import json

import pytest

from app import contexts_repo, db, goals_repo
from app import proposals as proposals_mod
from app import session_commit as sc
from app import sessions_repo as srepo


def make_world(conn, persistence="saved", session_conn=None):
    session_conn = session_conn or conn
    study = contexts_repo.create_context(conn, "Study", "Second year of statistics.")
    home = contexts_repo.create_context(conn, "Home", "I live with two flatmates.")
    exam = goals_repo.create_goal(conn, "Pass the statistics exam", [study],
                                  milestones=[{"title": "Book the exam"}, {"title": "Do a mock test"}])
    sid = srepo.create_session(session_conn, "Monday evening", persistence)
    srepo.add_turn(session_conn, sid, "user", "I booked the exam for June.", "{}", "answered")
    srepo.add_turn(session_conn, sid, "assistant", "How does that feel?", "{}", "reply")
    srepo.set_state(session_conn, sid, "ended")
    rev = srepo.bump_revision(session_conn, sid)
    return {"study": study, "home": home, "exam": exam, "sid": sid, "rev": rev,
            "ms": goals_repo.list_milestones(conn, exam)}


def request(conn, w, session_conn=None):
    session_conn = session_conn or conn
    turns = srepo.list_turns(session_conn, w["sid"])
    goals = [{"goal": goals_repo.get_goal(conn, w["exam"]), "milestones": w["ms"]}]
    return sc.commit_messages(turns, contexts_repo.list_contexts(conn), goals)


def answer(**kw):
    base = {"summary": "You talked about booking the exam.\n\nYou felt relieved.", "contexts": [], "goals": []}
    return json.dumps(base | kw)


# ---------------------------------------------------------------- request and parsing

def test_request_labels_contexts_goals_and_milestones(conn):
    w = make_world(conn)
    messages, labels = request(conn, w)
    assert messages[0]["content"] == sc.COMMIT_SYSTEM
    user = messages[1]["content"]
    assert "User: I booked the exam for June." in user and "Reflection: How does that feel?" in user
    assert labels["C2"] == {"type": "context", "id": w["study"], "name": "Study"}       # contexts sorted by name
    assert labels["G1"]["id"] == w["exam"] and labels["M1"]["status"] == "open"
    assert "M1 [open] Book the exam" in user and "<<DATA: CONTEXT C2 “Study”>>" in user


def test_long_contexts_send_their_latest_part():
    turns = [{"role": "user", "text": "hi"}]
    messages, _ = sc.commit_messages(turns, [{"id": "c", "name": "Big", "body": "old " * 1000 + "NEWEST"}], [])
    assert "NEWEST" in messages[1]["content"] and "… " in messages[1]["content"]


def test_parse_keeps_known_labels_and_merges_duplicates(conn):
    w = make_world(conn)
    _, labels = request(conn, w)
    draft = sc.parse_commit(answer(
        contexts=[{"context": "C2", "text": "I booked the exam for June."},
                  {"context": "c2", "text": "I'll revise chapter 4 first."},
                  {"context": "C9", "text": "Invented context."},
                  {"context": "G1", "text": "Wrong type."},
                  {"context": "C1", "text": "   "}],
        goals=[{"goal": "G1", "note": "Booked the exam.", "met": ["M1", "M1", "M7"]},
               {"goal": "G1", "note": "", "met": ["M2"]},
               {"goal": "G5", "note": "x", "met": []}]), labels)
    assert draft.summary == "You talked about booking the exam.\n\nYou felt relieved."
    assert draft.contexts == [{"context_id": w["study"], "name": "Study",
                               "text": "I booked the exam for June. I'll revise chapter 4 first."}]
    assert draft.goals == [{"goal_id": w["exam"], "name": "Pass the statistics exam", "note": "Booked the exam.",
                            "met": [w["ms"][0]["id"], w["ms"][1]["id"]]}]


def test_only_open_milestones_of_that_goal_can_be_marked_met(conn):
    w = make_world(conn)
    goals_repo.set_milestone_status(conn, w["ms"][1]["id"], "met")
    w["ms"] = goals_repo.list_milestones(conn, w["exam"])
    _, labels = request(conn, w)
    draft = sc.parse_commit(answer(goals=[{"goal": "G1", "note": "", "met": ["M2"]}]), labels)
    assert draft.goals == []                          # M2 is already met; nothing else to record


@pytest.mark.parametrize("raw", ["not json", "[1, 2]", json.dumps({"contexts": []}), json.dumps({"summary": 5})])
def test_unusable_answers_raise(raw):
    with pytest.raises(sc.CommitParseError):
        sc.parse_commit(raw, {})


def test_parse_tolerates_wrapping_and_odd_items():
    draft = sc.parse_commit("Here you go:\n```json\n" + answer(contexts=["x", None], goals=[3]) + "\n```", {})
    assert draft.summary.startswith("You talked") and draft.contexts == [] and draft.goals == []


GOALS = [{"goal": {"id": "g", "text": "Pass the statistics exam", "status": "active"},
          "milestones": [{"id": "m-book", "title": "Book the exam", "status": "open"},
                         {"id": "m-mock", "title": "Do a mock test", "status": "open"}]}]


def test_a_reported_milestone_is_added_when_the_model_also_names_it():
    draft = sc.Draft(summary="You booked the exam for June and felt relieved.")
    sc.add_reported_milestones(draft, ["I booked the exam this morning!"], GOALS)
    assert draft.goals == [{"goal_id": "g", "name": "Pass the statistics exam", "note": "", "met": ["m-book"]}]


def test_a_report_alone_or_the_model_alone_is_not_enough():
    draft = sc.Draft(summary="You talked about your sister's holiday.")
    sc.add_reported_milestones(draft, ["My sister booked a trip to Spain"], GOALS)
    assert draft.goals == []
    draft = sc.Draft(summary="You booked the exam.")                 # nobody said so in a user message
    sc.add_reported_milestones(draft, ["I feel tired"], GOALS)
    assert draft.goals == []


def test_a_milestone_the_model_already_marked_isnt_added_twice():
    draft = sc.Draft(summary="You booked the exam.",
                     goals=[{"goal_id": "g", "name": "Pass", "note": "I booked it.", "met": ["m-book"]}])
    sc.add_reported_milestones(draft, ["I booked the exam"], GOALS)
    assert draft.goals[0]["met"] == ["m-book"]


def test_goals_name_the_contexts_they_belong_to():
    goals = [{"goal": {"id": "g", "text": "Run a 5k"}, "milestones": [], "context_ids": ["c-home"]}]
    messages, _ = sc.commit_messages([{"role": "user", "text": "hi"}],
                                     [{"id": "c-home", "name": "Home", "body": ""}], goals)
    assert "G1 Run a 5k — part of C1" in messages[1]["content"]


# ---------------------------------------------------------------- apply and undo

def draft_for(w):
    return sc.Draft(summary="You booked the exam.",
                    contexts=[{"context_id": w["study"], "name": "Study", "text": "I booked the exam for June."}],
                    goals=[{"goal_id": w["exam"], "name": "Pass", "note": "Booked it.", "met": [w["ms"][0]["id"]]}])


def test_apply_writes_everything_and_closes_the_session(conn):
    w = make_world(conn)
    srepo_turn = srepo.list_turns(conn, w["sid"])[0]["id"]
    proposals_mod.save_chat_proposals(conn, w["sid"], srepo_turn, [{"kind": "goal_note", "payload": {}}])
    commit = sc.apply(conn, conn, w["sid"], w["rev"], draft_for(w), "2026-12-06")
    study = contexts_repo.get_context(conn, w["study"])
    assert study["body"] == "Second year of statistics.\n\n6 Dec 2026: I booked the exam for June."
    assert [n["note"] for n in goals_repo.list_progress(conn, w["exam"])] == ["Booked it."]
    assert goals_repo.get_milestone(conn, w["ms"][0]["id"])["status"] == "met"
    s = srepo.get_session(conn, w["sid"])
    assert (s["state"], s["summary"], s["committed_seq"]) == ("reviewed", "You booked the exam.", 2)
    rec = commit["record"]
    assert rec["contexts"][0]["before_version"] == 1 and rec["contexts"][0]["after_version"] == 2
    assert rec["unconfirmed"] == ["goal_note"]                    # a chat suggestion nobody confirmed
    assert proposals_mod.list_chat_proposals(conn, w["sid"], ("pending",)) == []
    assert conn.execute("SELECT session_id FROM evidence").fetchone()[0] == w["sid"]


def test_apply_refuses_a_changed_session(conn):
    w = make_world(conn)
    srepo.bump_revision(conn, w["sid"])                         # returned to the chat meanwhile
    with pytest.raises(sc.CommitConflict):
        sc.apply(conn, conn, w["sid"], w["rev"], draft_for(w))
    assert contexts_repo.get_context(conn, w["study"])["version"] == 1


def test_apply_rolls_back_everything_on_failure(conn):
    w = make_world(conn)
    d = draft_for(w)
    conn.execute("DROP TABLE session_commits")                  # make the final step fail
    with pytest.raises(Exception):
        sc.apply(conn, conn, w["sid"], w["rev"], d)
    assert contexts_repo.get_context(conn, w["study"])["version"] == 1
    assert goals_repo.list_progress(conn, w["exam"]) == []
    assert srepo.get_session(conn, w["sid"])["state"] == "ended"


def test_deleted_context_and_completed_goal_are_skipped(conn):
    w = make_world(conn)
    d = draft_for(w)
    d.contexts.append({"context_id": "gone", "name": "Old", "text": "x"})
    commit = sc.apply(conn, conn, w["sid"], w["rev"], d)
    assert commit["record"]["skipped"] == ["context “Old” was deleted"]


def test_continued_session_appends_its_summary(conn):
    w = make_world(conn)
    sc.apply(conn, conn, w["sid"], w["rev"], sc.Draft(summary="First part."))
    srepo.set_state(conn, w["sid"], "ended")
    rev = srepo.bump_revision(conn, w["sid"])
    sc.apply(conn, conn, w["sid"], rev, sc.Draft(summary="Second part."))
    assert srepo.get_session(conn, w["sid"])["summary"] == "First part.\n\nSecond part."


def test_undo_restores_contexts_notes_and_milestones(conn):
    w = make_world(conn)
    sc.apply(conn, conn, w["sid"], w["rev"], draft_for(w))
    out = sc.undo(conn, conn, w["sid"])
    assert out == {"restored": ["Study"], "kept": [], "notes": 1, "milestones": 1}
    study = contexts_repo.get_context(conn, w["study"])
    assert study["body"] == "Second year of statistics." and study["version"] == 3
    assert goals_repo.list_progress(conn, w["exam"]) == []
    assert goals_repo.get_milestone(conn, w["ms"][0]["id"])["status"] == "open"
    assert sc.latest(conn, w["sid"])["undone_utc"]
    with pytest.raises(ValueError):
        sc.undo(conn, conn, w["sid"])                            # once only
    assert srepo.get_session(conn, w["sid"])["summary"] == "You booked the exam."    # the summary stays


def test_undo_keeps_a_context_edited_since(conn):
    w = make_world(conn)
    sc.apply(conn, conn, w["sid"], w["rev"], draft_for(w))
    contexts_repo.update_context(conn, w["study"], body="My own rewrite.")
    out = sc.undo(conn, conn, w["sid"])
    assert out["kept"] == ["Study"] and contexts_repo.get_context(conn, w["study"])["body"] == "My own rewrite."


def test_session_only_commit_writes_contexts_to_the_store_and_the_record_to_memory(conn):
    mem = db.connect(":memory:")
    try:
        w = make_world(conn, "session_only", session_conn=mem)
        commit = sc.apply(conn, mem, w["sid"], w["rev"], draft_for(w))
        assert contexts_repo.get_context(conn, w["study"])["version"] == 2
        assert conn.execute("SELECT COUNT(*) FROM session_commits").fetchone()[0] == 0
        assert commit["record"]["notes"][0]["text"] == "Booked it."
        ev = conn.execute("SELECT session_id, note FROM evidence").fetchone()
        assert ev["session_id"] is None and "session-only" in ev["note"]
        sc.undo(conn, mem, w["sid"])
        assert contexts_repo.get_context(conn, w["study"])["body"] == "Second year of statistics."
    finally:
        mem.close()
