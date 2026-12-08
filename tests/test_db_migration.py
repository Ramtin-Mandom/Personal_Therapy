"""Schema version 3 and the migrations from versions 1 (app 0.1.0) and 2. Synthetic rows only."""
import os
import sqlite3

from app import db

V1_SQL = open(os.path.join(os.path.dirname(__file__), "fixtures", "schema_v1.sql"), encoding="utf-8").read()
NEW_TABLES = {"contexts", "goal_contexts", "milestones", "applied_proposals", "chat_proposals", "redactions"}


def tables(conn):
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def columns(conn, table):
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def make_v1(path, with_goal=True):
    c = sqlite3.connect(path)
    c.executescript(V1_SQL)
    c.execute("INSERT INTO meta(key, value) VALUES('schema_version', '1')")
    c.execute("INSERT INTO sessions(id, title, persistence, state, revision, feeling, depth, approach, "
              "created_utc, updated_utc) VALUES('s1', 'Monday evening', 'saved', 'reviewed', 1, 'tired', "
              "'deep', 'supportive', '2026-12-01T10:00:00+00:00', '2026-12-01T10:00:00+00:00')")
    c.execute("INSERT INTO turns(id, session_id, seq, role, text, created_utc, settings_json, delivery) "
              "VALUES('t1', 's1', 1, 'user', 'A synthetic line.', '2026-12-01T10:00:00+00:00', '{}', 'answered')")
    if with_goal:
        c.execute("INSERT INTO goals(id, text, target, status, pinned, created_utc, updated_utc) VALUES('g1', "
                  "'Practice twice a week', '', 'paused', 1, '2026-12-01T10:00:00+00:00', "
                  "'2026-12-01T10:00:00+00:00')")
        c.execute("INSERT INTO progress(id, goal_id, kind, note, entry_date, origin, created_utc) VALUES('p1', "
                  "'g1', 'setback', 'Skipped Tuesday', '2026-12-02', 'user_entry', '2026-12-02T10:00:00+00:00')")
        c.execute("INSERT INTO memories(id, kind, text, origin, goal_id, confirmed_utc) VALUES('m1', "
                  "'helpful_strategy', 'Open one question', 'user_statement', 'g1', '2026-12-01T10:00:00+00:00')")
        c.execute("INSERT INTO evidence(record_id, session_id, turn_id, speaker) VALUES('m1', 's1', 't1', 'user')")
    c.commit()
    c.close()


def test_fresh_database_is_version_4(conn):
    assert db.schema_version(conn) == db.SCHEMA_VERSION == 5
    assert "session_commits" in tables(conn)
    assert NEW_TABLES <= tables(conn)
    assert {"route", "provider", "provider_conversation", "provider_state", "context_ids",
            "consent_json", "committed_seq"} <= columns(conn, "sessions")
    assert {"route", "outbound_text", "remote_state"} <= columns(conn, "turns")
    assert {"outcome", "completed_utc"} <= columns(conn, "goals")
    conn.execute("INSERT INTO goals(id, text, status, created_utc, updated_utc) VALUES('g', 'x', 'completed', "
                 "'t', 't')")
    conn.execute("INSERT INTO progress(id, goal_id, kind, note, entry_date, origin, created_utc) VALUES('p', 'g', "
                 "'note', 'n', '2026-12-06', 'user_entry', 't')")


def test_v1_file_migrates_and_keeps_history(tmp_path):
    path = str(tmp_path / "reflection.db")
    make_v1(path)
    conn = db.connect(path)
    try:
        assert db.schema_version(conn) == 5
        assert NEW_TABLES | {"session_commits"} <= tables(conn)
        s = conn.execute("SELECT * FROM sessions WHERE id = 's1'").fetchone()
        assert (s["title"], s["approach"], s["route"], s["context_ids"], s["provider_state"]) == \
            ("Monday evening", "supportive", "local", "[]", "none")
        assert s["committed_seq"] == 1             # a reviewed session's turns count as already reviewed
        assert conn.execute("SELECT text, remote_state FROM turns WHERE id = 't1'").fetchone()[:] == \
            ("A synthetic line.", "")
        g = conn.execute("SELECT * FROM goals WHERE id = 'g1'").fetchone()
        assert (g["text"], g["status"], g["pinned"], g["outcome"]) == ("Practice twice a week", "paused", 1, "")
        assert conn.execute("SELECT note FROM progress WHERE id = 'p1'").fetchone()[0] == "Skipped Tuesday"
        assert conn.execute("SELECT goal_id FROM memories WHERE id = 'm1'").fetchone()[0] == "g1"
        ctx = conn.execute("SELECT c.name FROM goal_contexts gc JOIN contexts c ON c.id = gc.context_id "
                           "WHERE gc.goal_id = 'g1'").fetchall()
        assert [r[0] for r in ctx] == ["My goals"]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        conn.execute("DELETE FROM goals WHERE id = 'g1'")          # cascades still work after the rebuild
        assert conn.execute("SELECT COUNT(*) FROM progress").fetchone()[0] == 0
        assert conn.execute("SELECT goal_id FROM memories WHERE id = 'm1'").fetchone()[0] is None
    finally:
        conn.close()


def test_v1_without_goals_gets_no_placeholder_context(tmp_path):
    path = str(tmp_path / "reflection.db")
    make_v1(path, with_goal=False)
    conn = db.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM contexts").fetchone()[0] == 0
    conn.close()


def test_migration_runs_once(tmp_path):
    path = str(tmp_path / "reflection.db")
    make_v1(path)
    db.connect(path).close()
    conn = db.connect(path)
    assert db.schema_version(conn) == 5
    assert conn.execute("SELECT COUNT(*) FROM contexts").fetchone()[0] == 1
    conn.close()


def test_newer_database_is_refused(tmp_path):
    path = str(tmp_path / "reflection.db")
    db.connect(path).close()
    c = sqlite3.connect(path)
    c.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
    c.commit()
    c.close()
    try:
        db.connect(path)
    except db.SchemaTooNew:
        pass
    else:
        raise AssertionError("expected SchemaTooNew")


def test_a_copy_is_kept_before_upgrading(tmp_path):
    path = str(tmp_path / "reflection.db")
    make_v1(path)
    db.connect(path).close()
    copy = sqlite3.connect(path + ".v1.bak")
    assert copy.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0] == "1"
    assert copy.execute("SELECT text FROM goals").fetchone()[0] == "Practice twice a week"
    copy.close()
    fresh = str(tmp_path / "fresh.db")
    db.connect(fresh).close()
    import os
    assert not os.path.exists(fresh + ".v1.bak") and not os.path.exists(fresh + ".v2.bak")


def test_v2_file_gains_committed_seq(tmp_path, monkeypatch):
    path = str(tmp_path / "reflection.db")
    make_v1(path)
    with monkeypatch.context() as m:              # stop at version 2, as the 0.2 build before this one did
        m.setattr(db, "SCHEMA_VERSION", 2)
        c = db.connect(path)
        assert "committed_seq" not in columns(c, "sessions")
        c.execute("INSERT INTO sessions(id, title, persistence, state, created_utc, updated_utc) "
                  "VALUES('s2', 'Open one', 'saved', 'open', 'x', 'x')")
        c.execute("INSERT INTO turns(id, session_id, seq, role, text, created_utc, settings_json, delivery) "
                  "VALUES('t2', 's2', 1, 'user', 'Still talking.', 'x', '{}', 'answered')")
        c.commit()
        c.close()
    conn = db.connect(path)
    try:
        assert db.schema_version(conn) == 5
        seqs = dict(conn.execute("SELECT id, committed_seq FROM sessions").fetchall())
        assert seqs == {"s1": 1, "s2": 0}            # only reviewed sessions count as covered
        assert os.path.exists(path + ".v2.bak")
    finally:
        conn.close()
