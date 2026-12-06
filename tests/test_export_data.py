from app import db
from app.export_data import collect


def seed(conn):
    with conn:
        conn.execute("INSERT INTO sessions(id, title, persistence, state, created_utc, updated_utc, summary) "
                     "VALUES('s1', 'Monday evening', 'saved', 'reviewed', '2026-12-07T18:00:00+00:00', "
                     "'2026-12-07T19:00:00+00:00', 'Talked about starting.')")
        conn.execute("INSERT INTO sessions(id, title, persistence, state, created_utc, updated_utc) "
                     "VALUES('s2', 'Sunday morning', 'saved', 'open', '2026-12-06T09:00:00+00:00', "
                     "'2026-12-06T09:30:00+00:00')")
        for i, (sid, role, text) in enumerate([("s1", "user", "Hi"), ("s1", "assistant", "Hello"),
                                               ("s2", "journal", "Note")], start=1):
            conn.execute("INSERT INTO turns(id, session_id, seq, role, text, created_utc, settings_json, delivery) "
                         "VALUES(?, ?, ?, ?, ?, '2026-12-07T18:0' || ? || ':00+00:00', '{}', 'reply')",
                         (f"t{i}", sid, i, role, text, i))
        conn.execute("INSERT INTO goals(id, text, status, created_utc, updated_utc) VALUES('g1', 'Practice', "
                     "'active', '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00')")
        conn.execute("INSERT INTO progress(id, goal_id, kind, note, entry_date, origin, created_utc) VALUES"
                     "('p1', 'g1', 'progress', 'Old', '2026-12-01', 'user_entry', '2026-12-01T00:00:00+00:00')")
        conn.execute("INSERT INTO progress(id, goal_id, kind, note, entry_date, origin, created_utc) VALUES"
                     "('p2', 'g1', 'setback', 'New', '2026-12-05', 'user_entry', '2026-12-05T00:00:00+00:00')")
        conn.execute("INSERT INTO memories(id, kind, text, origin, confirmed_utc) VALUES('m1', 'pattern', "
                     "'Evenings are hard', 'user_statement', '2026-12-07T19:00:00+00:00')")
        conn.execute("INSERT INTO memories(id, kind, text, origin, confirmed_utc, active) VALUES('m2', 'pattern', "
                     "'Inactive', 'user_statement', '2026-12-07T19:00:00+00:00', 0)")
        conn.execute("INSERT INTO evidence(record_id, session_id, turn_id, speaker, note) "
                     "VALUES('m1', 's1', 't1', 'user', '')")


def test_collect_shapes(conn):
    seed(conn)
    data = collect(conn)
    assert set(data) == {"sessions", "contexts", "goals", "memories"}
    assert [s["id"] for s in data["sessions"]] == ["s1", "s2"]
    s1 = data["sessions"][0]
    assert s1["title"] == "Monday evening" and s1["summary"] == "Talked about starting."
    assert [t["text"] for t in s1["turns"]] == ["Hi", "Hello"]
    assert set(s1["turns"][0]) == {"id", "role", "text", "created_utc"}
    assert "draft_text" not in s1
    g = data["goals"][0]
    assert [p["note"] for p in g["progress"]] == ["New", "Old"]
    assert g["milestones"] == [] and g["context_ids"] == [] and g["outcome"] == ""
    assert [m["id"] for m in data["memories"]] == ["m1"]
    assert data["memories"][0]["evidence"] == [{"session_id": "s1", "turn_id": "t1", "speaker": "user", "note": ""}]


def test_collect_empty(conn):
    assert collect(conn) == {"sessions": [], "contexts": [], "goals": [], "memories": []}
