import pytest

from app import sessions_repo as repo

SETTINGS = '{"feeling": "tired", "depth": "deep", "approach": "supportive"}'


def test_create_and_get_session(conn):
    sid = repo.create_session(conn, "Monday evening", "saved")
    s = repo.get_session(conn, sid)
    assert s["id"] == sid and len(sid) == 32
    assert s["title"] == "Monday evening"
    assert s["persistence"] == "saved"
    assert s["state"] == "draft"
    assert s["draft_text"] == ""
    assert s["depth"] == "standard" and s["approach"] == "supportive" and s["feeling"] is None
    assert isinstance(s, dict)


def test_create_session_rejects_bad_persistence(conn):
    with pytest.raises(ValueError):
        repo.create_session(conn, "x", "cloud")


def test_get_missing_session_returns_none(conn):
    assert repo.get_session(conn, "nope") is None


def test_list_sessions_newest_first(conn):
    a = repo.create_session(conn, "A", "saved")
    b = repo.create_session(conn, "B", "saved")
    conn.execute("UPDATE sessions SET updated_utc = '2026-01-01T00:00:00+00:00' WHERE id = ?", (b,))
    conn.execute("UPDATE sessions SET updated_utc = '2026-02-01T00:00:00+00:00' WHERE id = ?", (a,))
    assert [s["id"] for s in repo.list_sessions(conn)] == [a, b]


def test_add_turns_sequence_and_open_state(conn):
    sid = repo.create_session(conn, "A", "saved")
    t1 = repo.add_turn(conn, sid, "user", "I opened the sheet.", SETTINGS, "pending")
    t2 = repo.add_turn(conn, sid, "assistant", "What helped?", SETTINGS, "reply")
    turns = repo.list_turns(conn, sid)
    assert [t["id"] for t in turns] == [t1, t2]
    assert [t["seq"] for t in turns] == [1, 2]
    assert turns[0]["role"] == "user" and turns[0]["delivery"] == "pending"
    assert turns[0]["settings_json"] == SETTINGS
    assert repo.get_session(conn, sid)["state"] == "open"


def test_add_turn_updates_session_time(conn):
    sid = repo.create_session(conn, "A", "saved")
    conn.execute("UPDATE sessions SET updated_utc = '2000-01-01T00:00:00+00:00' WHERE id = ?", (sid,))
    repo.add_turn(conn, sid, "journal", "Note", SETTINGS, "journal")
    assert repo.get_session(conn, sid)["updated_utc"] > "2000-01-01T00:00:00+00:00"


def test_add_turn_rejects_bad_role(conn):
    sid = repo.create_session(conn, "A", "saved")
    with pytest.raises(ValueError):
        repo.add_turn(conn, sid, "system", "x", SETTINGS, "pending")


def test_set_turn_delivery(conn):
    sid = repo.create_session(conn, "A", "saved")
    t1 = repo.add_turn(conn, sid, "user", "Hi", SETTINGS, "pending")
    repo.set_turn_delivery(conn, t1, "stopped")
    assert repo.list_turns(conn, sid)[0]["delivery"] == "stopped"


def test_draft_text(conn):
    sid = repo.create_session(conn, "A", "saved")
    repo.set_draft(conn, sid, "half a thought")
    assert repo.get_session(conn, sid)["draft_text"] == "half a thought"


def test_update_settings_and_rename(conn):
    sid = repo.create_session(conn, "A", "saved")
    repo.update_settings(conn, sid, "sad", "light", "solution_focused")
    repo.rename_session(conn, sid, "Renamed")
    s = repo.get_session(conn, sid)
    assert (s["feeling"], s["depth"], s["approach"], s["title"]) == ("sad", "light", "solution_focused", "Renamed")


def test_rename_rejects_blank(conn):
    sid = repo.create_session(conn, "A", "saved")
    with pytest.raises(ValueError):
        repo.rename_session(conn, sid, "   ")


def test_set_state_and_revision(conn):
    sid = repo.create_session(conn, "A", "saved")
    repo.set_state(conn, sid, "ended")
    assert repo.get_session(conn, sid)["state"] == "ended"
    assert repo.bump_revision(conn, sid) == 1
    assert repo.bump_revision(conn, sid) == 2
    with pytest.raises(ValueError):
        repo.set_state(conn, sid, "finished")


def test_discard_if_empty(conn):
    empty = repo.create_session(conn, "A", "saved")
    drafted = repo.create_session(conn, "B", "saved")
    repo.set_draft(conn, drafted, "text")
    used = repo.create_session(conn, "C", "saved")
    repo.add_turn(conn, used, "user", "Hi", SETTINGS, "pending")
    assert repo.discard_if_empty(conn, empty) is True
    assert repo.discard_if_empty(conn, drafted) is False
    assert repo.discard_if_empty(conn, used) is False
    assert repo.get_session(conn, empty) is None
    assert repo.get_session(conn, drafted) is not None


def test_titles(conn):
    repo.create_session(conn, "A", "saved")
    repo.create_session(conn, "B", "saved")
    assert sorted(repo.titles(conn)) == ["A", "B"]
