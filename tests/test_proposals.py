"""Validation and application of structured proposals from an answer. Synthetic data only."""
import pytest

from app import contexts_repo, goals_repo
from app import proposals as pr

LABELS = {"C1": {"type": "context", "id": "c1", "version": 2},
          "C2": {"type": "context", "id": "c2", "version": 1},
          "G1": {"type": "goal", "id": "g1", "status": "active"},
          "M1": {"type": "milestone", "id": "m1", "goal_id": "g1", "status": "open"},
          "M2": {"type": "milestone", "id": "m2", "goal_id": "g1", "status": "met"},
          "G2": {"type": "goal", "id": "g2", "status": "paused"},
          "M3": {"type": "milestone", "id": "m3", "goal_id": "g2", "status": "open"}}


def item(**kw):
    base = {"kind": "", "target": "", "change": "", "text": "", "replaces": "", "title": "", "outcome": "",
            "contexts": [], "milestones": [], "remove": [], "status": "", "note_kind": "", "reason": "because"}
    base.update(kw)
    return base


def parse(*items, requested=False):
    return pr.parse_proposals(list(items), LABELS, requested=requested)


def test_text_is_kept_as_written():
    [p] = parse(item(kind="goal_note", target="G1", note_kind="note", text="Ran with Alex in Leeds."))
    assert p["payload"]["text"] == "Ran with Alex in Leeds."


def test_request_only_kinds_need_a_request():
    asked = [item(kind="context_update", target="C1", text="Moved out."), item(kind="goal_status", target="G1",
             status="paused"), item(kind="goal_complete", target="G1"), item(kind="goal_delete", target="G2")]
    assert parse(*asked) == []              # a model can't do these on its own initiative
    props = parse(*asked, requested=True)
    assert [p["kind"] for p in props] == ["context_update", "goal_status", "goal_complete", "goal_delete"]
    assert props[0]["payload"] == {"context_id": "c1", "base_version": 2, "change": "append", "text": "Moved out.",
                                   "replaces": "", "reason": pr.REQUESTED}
    assert props[1]["payload"] == {"goal_id": "g1", "status": "paused", "reason": pr.REQUESTED}
    assert props[3]["payload"] == {"goal_id": "g2", "reason": pr.REQUESTED}


@pytest.mark.parametrize("bad", [
    item(kind="goal_status", target="G1", status="active"),       # already active
    item(kind="goal_status", target="G1", status="done"),
    item(kind="goal_status", target="M1", status="paused"),       # wrong label type
    item(kind="goal_delete", target="G9"),
    item(kind="context_update", target="C9", text="x"),
    item(kind="context_update", target="C1", text=" "),
])
def test_invalid_requested_proposals_are_dropped(bad):
    assert parse(bad, requested=True) == []


@pytest.mark.parametrize("bad", [
    item(kind="milestone_status", target="M7", status="met"),
    item(kind="milestone_status", target="M1", status="done"),
    item(kind="goal_note", target="G5", note_kind="note", text="x"),
    item(kind="goal_note", target="G1", note_kind="win", text="x"),
    item(kind="goal_new", title=" "),
    item(kind="mystery", text="x"),
    item(kind="dot_message", text="x"),                           # the message for Dot isn't a proposal
])
def test_invalid_proposals_are_dropped(bad):
    assert parse(bad) == []


def test_goal_new_keeps_only_given_contexts_and_valid_milestones():
    [p] = parse(item(kind="goal_new", title="Run a 5k", outcome="Finish without walking",
                     contexts=["C1", "C9", "C1"],
                     milestones=[{"title": "Run 2k", "criteria": "Logged once"}, {"title": " ", "criteria": ""}]))
    assert p["payload"] == {"title": "Run a 5k", "outcome": "Finish without walking", "context_ids": ["c1"],
                            "milestones": [{"title": "Run 2k", "criteria": "Logged once"}], "reason": "because"}


def test_milestone_met_and_setback_rules():
    props = parse(item(kind="milestone_status", target="M1", status="met", reason="Booked it"),
                  item(kind="milestone_status", target="M2", status="open", text="Lost the booking"),
                  item(kind="milestone_status", target="M2", status="met"))
    assert props[0]["kind"] == "milestone_status"
    assert props[0]["payload"] == {"milestone_id": "m1", "goal_id": "g1", "status": "met", "reason": "Booked it"}
    # reopening a met milestone isn't proposed on the model's own initiative: it becomes a setback note
    assert props[1]["kind"] == "goal_note"
    assert props[1]["payload"]["note_kind"] == "setback" and props[1]["payload"]["goal_id"] == "g1"
    assert len(props) == 2          # "met" for an already met milestone changes nothing and is dropped


def test_reopening_a_milestone_when_the_user_asked():
    [p] = parse(item(kind="milestone_status", target="M2", status="open"), requested=True)
    assert p["kind"] == "milestone_status" and p["payload"]["status"] == "open"


def ms(target="", title="", criteria=""):
    return {"target": target, "title": title, "criteria": criteria}


def test_goal_update_collects_each_kind_of_change():
    [p] = parse(item(kind="goal_update", target="G1", title="Run a 10k with Alex", outcome="",
                     milestones=[ms("", "Run 8k", "Logged once"), ms("M1", "", "Twice a week"),
                                 ms("M3", "Not mine")],          # another goal's milestone is ignored
                     remove=["M2", "M3", "M9"]))
    assert p["kind"] == "goal_update"
    assert p["payload"] == {"goal_id": "g1", "title": "Run a 10k with Alex", "outcome": "",
                            "add": [{"title": "Run 8k", "criteria": "Logged once"}],
                            "edit": [{"milestone_id": "m1", "title": "", "criteria": "Twice a week"}],
                            "remove": ["m2"], "reason": "because"}


@pytest.mark.parametrize("bad", [
    item(kind="goal_update", target="G9", title="X"),                     # not a goal that was sent
    item(kind="goal_update", target="M1", title="X"),                     # wrong label type
    item(kind="goal_update", target="G1"),                                # nothing changes
    item(kind="goal_update", target="G1", milestones=[ms("M3", "x")], remove=["M3"]),   # only another goal's
])
def test_goal_update_without_a_valid_change_is_dropped(bad):
    assert parse(bad) == []


def test_goal_update_does_not_reword_a_milestone_it_removes():
    [p] = parse(item(kind="goal_update", target="G1", milestones=[ms("M1", "New")], remove=["M1"]))
    assert p["payload"]["edit"] == [] and p["payload"]["remove"] == ["m1"]


def test_at_most_four_proposals():
    many = [item(kind="goal_note", target="G1", note_kind="note", text=f"n{i}") for i in range(7)]
    assert len(parse(*many)) == 4


# ---------------------------------------------------------------- applying

@pytest.fixture
def world(conn):
    c1 = contexts_repo.create_context(conn, "Study", "Second year.")
    g1 = goals_repo.create_goal(conn, "Pass the exam", [c1], milestones=[{"title": "Book the exam"}])
    m1 = goals_repo.list_milestones(conn, g1)[0]["id"]
    return conn, c1, g1, m1


def test_apply_context_update_checks_the_version(world):
    conn, c1, _, _ = world
    payload = {"context_id": c1, "base_version": 1, "change": "append", "text": "Exam in June.", "replaces": "",
               "reason": ""}
    pr.apply_now(conn, "context_update", payload, "p1", "user_statement", "2026-12-06")
    assert contexts_repo.get_context(conn, c1)["body"] == "Second year.\n\nExam in June."
    with pytest.raises(contexts_repo.ContextConflict):
        pr.apply_now(conn, "context_update", payload, "p2", "user_statement", "2026-12-06")   # now version 2
    assert contexts_repo.get_context(conn, c1)["version"] == 2


def test_apply_is_idempotent_per_proposal(world):
    conn, c1, g1, _ = world
    payload = {"goal_id": g1, "note_kind": "progress", "text": "Did a mock test", "reason": ""}
    first = pr.apply_now(conn, "goal_note", payload, "p-note", "user_statement", "2026-12-06")
    again = pr.apply_now(conn, "goal_note", payload, "p-note", "user_statement", "2026-12-06")
    assert first == again and len(goals_repo.list_progress(conn, g1)) == 1


def test_apply_goal_new_and_milestone(world):
    conn, c1, g1, m1 = world
    gid = pr.apply_now(conn, "goal_new", {"title": "Run a 5k", "outcome": "", "context_ids": [c1],
                                          "milestones": [{"title": "Run 2k", "criteria": "Once"}], "reason": ""},
                       "p-goal", "model_inference", "2026-12-06")
    assert goals_repo.get_goal(conn, gid)["text"] == "Run a 5k"
    assert [m["title"] for m in goals_repo.list_milestones(conn, gid)] == ["Run 2k"]
    pr.apply_now(conn, "milestone_status", {"milestone_id": m1, "goal_id": g1, "status": "met", "reason": ""},
                 "p-ms", "user_statement", "2026-12-06")
    assert goals_repo.progress_summary(conn, g1)["all_met"]


def test_apply_goal_new_without_context_is_refused(world):
    conn = world[0]
    with pytest.raises(ValueError):
        pr.apply_now(conn, "goal_new", {"title": "X", "outcome": "", "context_ids": [], "milestones": [],
                                        "reason": ""}, "p", "model_inference", "2026-12-06")
    assert conn.execute("SELECT COUNT(*) FROM applied_proposals").fetchone()[0] == 0


def test_failed_apply_rolls_back(world):
    conn, c1, _, _ = world
    with pytest.raises(ValueError):
        pr.apply_now(conn, "goal_new", {"title": "X", "outcome": "", "context_ids": [c1],
                                        "milestones": [{"title": " ", "criteria": ""}], "reason": ""},
                     "p", "model_inference", "2026-12-06")
    assert [g["text"] for g in goals_repo.list_goals(conn)] == ["Pass the exam"]


def test_chat_proposal_storage(conn):
    conn.execute("INSERT INTO sessions(id, title, persistence, state, created_utc, updated_utc) "
                 "VALUES('s', 't', 'saved', 'open', 'x', 'x')")
    ids = pr.save_chat_proposals(conn, "s", "t1", [{"kind": "goal_note", "payload": {"text": "a"}, "reason": "r"}])
    rows = pr.list_chat_proposals(conn, "s")
    assert [r["id"] for r in rows] == ids and rows[0]["payload"] == {"text": "a"} and rows[0]["status"] == "pending"
    pr.update_chat_proposal(conn, ids[0], payload={"text": "b"})
    pr.update_chat_proposal(conn, ids[0], status="accepted")
    row = pr.list_chat_proposals(conn, "s")[0]
    assert row["payload"] == {"text": "b"} and row["status"] == "accepted" and row["decided_utc"]
    assert pr.list_chat_proposals(conn, "s", statuses=("pending",)) == []


def test_apply_goal_update(world):
    conn, c1, g1, m1 = world
    m2 = goals_repo.add_milestone(conn, g1, "Mock test", "Scored once")
    goals_repo.set_milestone_status(conn, m1, "met")
    payload = {"goal_id": g1, "title": "Pass the exam in June", "outcome": "", "reason": "",
               "add": [{"title": "Revise chapter 4", "criteria": "Notes written"}],
               "edit": [{"milestone_id": m1, "title": "Book the June exam", "criteria": ""}], "remove": [m2]}
    assert pr.apply_now(conn, "goal_update", payload, "p-up", "model_inference", "2026-12-06") == g1
    g = goals_repo.get_goal(conn, g1)
    assert (g["text"], g["outcome"]) == ("Pass the exam in June", "")         # blank outcome keeps the current one
    rows = [(m["title"], m["criteria"], m["status"]) for m in goals_repo.list_milestones(conn, g1)]
    assert rows == [("Book the June exam", "", "met"), ("Revise chapter 4", "Notes written", "open")]
    assert pr.apply_now(conn, "goal_update", payload, "p-up", "model_inference", "2026-12-06") == g1   # once only
    assert len(goals_repo.list_milestones(conn, g1)) == 2


def test_goal_update_refused_when_the_goal_moved_on(world):
    conn, c1, g1, m1 = world
    gone = {"goal_id": g1, "title": "", "outcome": "", "add": [], "remove": [], "reason": "",
            "edit": [{"milestone_id": "deleted", "title": "x", "criteria": ""}]}
    with pytest.raises(ValueError):
        pr.apply_now(conn, "goal_update", gone, "p1", "model_inference", "2026-12-06")
    goals_repo.set_milestone_status(conn, m1, "met")
    goals_repo.complete_goal(conn, g1)
    with pytest.raises(ValueError):
        pr.apply_now(conn, "goal_update", {**gone, "edit": [], "title": "Renamed"}, "p2", "model_inference",
                     "2026-12-06")
    assert goals_repo.get_goal(conn, g1)["text"] == "Pass the exam"
    assert conn.execute("SELECT COUNT(*) FROM applied_proposals").fetchone()[0] == 0
