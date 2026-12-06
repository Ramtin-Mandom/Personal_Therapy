import pytest

from app import contexts_repo as repo
from app import goals_repo


def test_create_list_and_get(conn):
    a = repo.create_context(conn, "  Study ", "Second-year courses.")
    b = repo.create_context(conn, "Family")
    assert [c["name"] for c in repo.list_contexts(conn)] == ["Family", "Study"]
    c = repo.get_context(conn, a)
    assert (c["name"], c["body"], c["version"]) == ("Study", "Second-year courses.", 1)
    assert repo.get_context(conn, "missing") is None
    assert b != a


def test_names_are_required_and_unique_ignoring_case(conn):
    repo.create_context(conn, "Study")
    with pytest.raises(ValueError):
        repo.create_context(conn, "  ")
    with pytest.raises(ValueError, match="already"):
        repo.create_context(conn, "study")


def test_update_bumps_version_and_checks_expected_version(conn):
    cid = repo.create_context(conn, "Study", "One.")
    assert repo.update_context(conn, cid, body="One. Two.", expected_version=1) == 2
    with pytest.raises(repo.ContextConflict):
        repo.update_context(conn, cid, body="stale edit", expected_version=1)
    assert repo.get_context(conn, cid)["body"] == "One. Two."
    assert repo.update_context(conn, cid, name="Courses") == 3
    with pytest.raises(ValueError):
        repo.update_context(conn, cid, name=" ")


def test_apply_change_append_and_replace():
    assert repo.apply_change("", "append", "New fact.") == "New fact."
    assert repo.apply_change("Old.", "append", "New fact.") == "Old.\n\nNew fact."
    assert repo.apply_change("Lives in A. Likes tea.", "replace", "Lives in B.", "Lives in A.") == \
        "Lives in B. Likes tea."
    with pytest.raises(repo.ContextConflict):
        repo.apply_change("Lives in A.", "replace", "Lives in B.", "Lives in C.")
    with pytest.raises(repo.ContextConflict):
        repo.apply_change("x x", "replace", "y", "x")         # ambiguous: more than one match
    with pytest.raises(ValueError):
        repo.apply_change("x", "rewrite", "y")
    with pytest.raises(ValueError):
        repo.apply_change("x", "append", "  ")


def test_delete_is_blocked_while_it_is_an_active_goals_only_context(conn):
    study = repo.create_context(conn, "Study")
    health = repo.create_context(conn, "Health")
    g = goals_repo.create_goal(conn, "Pass the exam", [study])
    preview = repo.deletion_preview(conn, study)
    assert [x["text"] for x in preview["blocking"]] == ["Pass the exam"]
    with pytest.raises(repo.ContextInUse):
        repo.delete_context(conn, study)
    goals_repo.set_goal_contexts(conn, g, [study, health])
    assert repo.deletion_preview(conn, study)["blocking"] == []
    repo.delete_context(conn, study)
    assert goals_repo.goal_context_ids(conn, g) == [health]
    assert repo.get_context(conn, study) is None


def test_deleting_an_achievements_context_keeps_the_achievement(conn):
    cid = repo.create_context(conn, "Study")
    g = goals_repo.create_goal(conn, "Pass the exam", [cid], milestones=[{"title": "Book the exam"}])
    goals_repo.set_milestone_status(conn, goals_repo.list_milestones(conn, g)[0]["id"], "met")
    goals_repo.complete_goal(conn, g)
    repo.delete_context(conn, cid)
    assert [a["id"] for a in goals_repo.list_achievements(conn)] == [g]
    assert goals_repo.goal_context_ids(conn, g) == []
