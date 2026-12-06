import pytest

from app import contexts_repo
from app import goals_repo as repo


@pytest.fixture
def ctx(conn):
    return contexts_repo.create_context(conn, "Study")


def test_create_and_list_goal(conn, ctx):
    gid = repo.create_goal(conn, "  Practice twice a week ", [ctx], target="twice", target_date="2026-12-31")
    goals = repo.list_goals(conn)
    assert len(goals) == 1
    g = goals[0]
    assert g["id"] == gid and g["text"] == "Practice twice a week"
    assert g["target"] == "twice" and g["target_date"] == "2026-12-31"
    assert g["status"] == "active" and g["pinned"] == 0


def test_create_goal_rejects_blank(conn, ctx):
    with pytest.raises(ValueError):
        repo.create_goal(conn, "  ", [ctx])


def test_first_goal_is_pinned_automatically(conn, ctx):
    a = repo.create_goal(conn, "A", [ctx], pin=True)
    b = repo.create_goal(conn, "B", [ctx])
    assert repo.get_pinned_goal(conn)["id"] == a
    repo.pin_goal(conn, b)
    assert repo.get_pinned_goal(conn)["id"] == b
    assert [g["pinned"] for g in repo.list_goals(conn)] == [1, 0]


def test_list_goals_order_and_closed_filter(conn, ctx):
    a = repo.create_goal(conn, "A", [ctx])
    b = repo.create_goal(conn, "B", [ctx])
    c = repo.create_goal(conn, "C", [ctx])
    conn.execute("UPDATE goals SET updated_utc = '2026-01-01T00:00:00+00:00' WHERE id = ?", (a,))
    conn.execute("UPDATE goals SET updated_utc = '2026-03-01T00:00:00+00:00' WHERE id = ?", (b,))
    conn.execute("UPDATE goals SET updated_utc = '2026-02-01T00:00:00+00:00' WHERE id = ?", (c,))
    repo.pin_goal(conn, a)
    conn.execute("UPDATE goals SET updated_utc = '2026-01-01T00:00:00+00:00' WHERE id = ?", (a,))
    assert [g["id"] for g in repo.list_goals(conn)] == [a, b, c]
    repo.update_goal(conn, c, status="closed")
    assert [g["id"] for g in repo.list_goals(conn, include_closed=False)] == [a, b]


def test_update_goal_fields_and_validation(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    repo.update_goal(conn, gid, text="Study twice", status="paused", target="2 sessions")
    g = repo.get_goal(conn, gid)
    assert (g["text"], g["status"], g["target"]) == ("Study twice", "paused", "2 sessions")
    with pytest.raises(ValueError):
        repo.update_goal(conn, gid, status="finished")
    with pytest.raises(ValueError):
        repo.update_goal(conn, gid, colour="red")
    with pytest.raises(ValueError):
        repo.update_goal(conn, gid, text=" ")


def test_get_pinned_none(conn):
    assert repo.get_pinned_goal(conn) is None
    assert repo.get_goal(conn, "missing") is None


def test_progress_entries(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    p1 = repo.add_progress(conn, gid, "progress", " Opened one question ", "2026-12-01")
    p2 = repo.add_progress(conn, gid, "setback", "Stopped after opening", "2026-12-03", origin="user_statement")
    entries = repo.list_progress(conn, gid)
    assert [e["id"] for e in entries] == [p2, p1]
    assert entries[1]["note"] == "Opened one question"
    assert entries[1]["origin"] == "user_entry"
    assert entries[0]["kind"] == "setback"


def test_progress_validation(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    with pytest.raises(ValueError):
        repo.add_progress(conn, gid, "win", "x", "2026-12-01")
    with pytest.raises(ValueError):
        repo.add_progress(conn, gid, "progress", " ", "2026-12-01")
    with pytest.raises(ValueError):
        repo.add_progress(conn, gid, "progress", "x", "12/01/2026")


def test_list_progress_across_goals_and_limit(conn, ctx):
    a = repo.create_goal(conn, "A", [ctx])
    b = repo.create_goal(conn, "B", [ctx])
    repo.add_progress(conn, a, "progress", "one", "2026-12-01")
    repo.add_progress(conn, b, "progress", "two", "2026-12-02")
    repo.add_progress(conn, a, "progress", "three", "2026-12-03")
    assert [e["note"] for e in repo.list_progress(conn)] == ["three", "two", "one"]
    assert [e["note"] for e in repo.list_progress(conn, limit=1)] == ["three"]


def test_delete_progress_and_goal(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    pid = repo.add_progress(conn, gid, "progress", "one", "2026-12-01")
    repo.delete_progress(conn, pid)
    assert repo.list_progress(conn, gid) == []
    repo.add_progress(conn, gid, "progress", "two", "2026-12-01")
    repo.delete_goal(conn, gid)
    assert repo.list_goals(conn) == [] and repo.list_progress(conn) == []


def test_create_goal_needs_an_existing_context(conn):
    with pytest.raises(ValueError, match="context"):
        repo.create_goal(conn, "A", [])
    with pytest.raises(ValueError, match="context"):
        repo.create_goal(conn, "A", ["missing"])
    assert repo.list_goals(conn) == []


def test_goal_with_outcome_contexts_and_milestones(conn, ctx):
    other = contexts_repo.create_context(conn, "Health")
    gid = repo.create_goal(conn, "Pass the exam", [ctx, other], outcome="A pass in June",
                           milestones=[{"title": "Book the exam", "criteria": "Confirmation email"},
                                       {"title": "Two mock tests"}])
    g = repo.get_goal(conn, gid)
    assert g["outcome"] == "A pass in June" and g["status"] == "active"
    assert sorted(repo.goal_context_ids(conn, gid)) == sorted([ctx, other])
    ms = repo.list_milestones(conn, gid)
    assert [(m["title"], m["criteria"], m["status"], m["position"]) for m in ms] ==         [("Book the exam", "Confirmation email", "open", 0), ("Two mock tests", "", "open", 1)]


def test_set_goal_contexts_requires_one(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    with pytest.raises(ValueError):
        repo.set_goal_contexts(conn, gid, [])
    assert repo.goal_context_ids(conn, gid) == [ctx]


def test_milestones_crud_and_progress_label(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    assert repo.progress_summary(conn, gid) == {"met": 0, "total": 0, "all_met": False,
                                                "label": "No milestones set"}
    m1 = repo.add_milestone(conn, gid, "Book the exam", "Confirmation email")
    m2 = repo.add_milestone(conn, gid, "Two mock tests")
    repo.add_milestone(conn, gid, "Revise chapter 3")
    with pytest.raises(ValueError):
        repo.add_milestone(conn, gid, " ")
    repo.set_milestone_status(conn, m1, "met")
    assert repo.list_milestones(conn, gid)[0]["met_utc"]
    repo.set_milestone_status(conn, m2, "met")
    assert repo.progress_summary(conn, gid)["label"] == "2 of 3 milestones met"
    with pytest.raises(ValueError):
        repo.set_milestone_status(conn, m1, "done")
    repo.update_milestone(conn, m2, title="Three mock tests", criteria="Scores written down")
    assert repo.get_milestone(conn, m2)["title"] == "Three mock tests"
    repo.set_milestone_status(conn, m2, "open")
    assert repo.get_milestone(conn, m2)["met_utc"] is None
    repo.delete_milestone(conn, m2)
    assert repo.progress_summary(conn, gid)["label"] == "1 of 2 milestones met"


def test_milestone_label():
    assert repo.milestone_label(0, 0) == "No milestones set"
    assert repo.milestone_label(1, 1) == "1 of 1 milestone met"
    assert repo.milestone_label(2, 4) == "2 of 4 milestones met"


def test_complete_goal_moves_it_to_achievements(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx], pin=True, milestones=[{"title": "One"}, {"title": "Two"}])
    ms = repo.list_milestones(conn, gid)
    repo.set_milestone_status(conn, ms[0]["id"], "met")
    with pytest.raises(ValueError, match="milestones"):
        repo.complete_goal(conn, gid)
    repo.set_milestone_status(conn, ms[1]["id"], "met")
    repo.add_progress(conn, gid, "note", "Felt good", "2026-12-06")
    repo.complete_goal(conn, gid)
    g = repo.get_goal(conn, gid)
    assert g["status"] == "completed" and g["completed_utc"] and g["pinned"] == 0
    assert repo.list_goals(conn) == [] and repo.get_pinned_goal(conn) is None
    ach = repo.list_achievements(conn)
    assert [a["id"] for a in ach] == [gid]
    assert repo.goal_context_ids(conn, gid) == [ctx]
    assert [e["note"] for e in repo.list_progress(conn, gid)] == ["Felt good"]


def test_complete_goal_without_milestones_is_refused(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    with pytest.raises(ValueError):
        repo.complete_goal(conn, gid)


def test_goals_for_contexts_share_one_record(conn, ctx):
    other = contexts_repo.create_context(conn, "Health")
    third = contexts_repo.create_context(conn, "Work")
    shared = repo.create_goal(conn, "Shared", [ctx, other], milestones=[{"title": "x"}])
    repo.create_goal(conn, "Work only", [third])
    assert [g["id"] for g in repo.goals_for_contexts(conn, [ctx])] == [shared]
    assert [g["id"] for g in repo.goals_for_contexts(conn, [ctx, other])] == [shared]   # once, not twice
    m = repo.list_milestones(conn, shared)[0]["id"]
    repo.set_milestone_status(conn, m, "met")
    for c in (ctx, other):
        g = repo.goals_for_contexts(conn, [c])[0]
        assert repo.progress_summary(conn, g["id"])["label"] == "1 of 1 milestone met"
    assert repo.goals_for_contexts(conn, []) == []


def test_note_kind_is_accepted(conn, ctx):
    gid = repo.create_goal(conn, "A", [ctx])
    repo.add_progress(conn, gid, "note", "Plain note", "2026-12-06")
    assert repo.list_progress(conn, gid)[0]["kind"] == "note"
