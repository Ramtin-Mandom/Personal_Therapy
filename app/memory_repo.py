"""Approved memory from earlier versions (0.1 and early 0.2), when a session review saved patterns,
preferences, strategies and next steps item by item.

Nothing creates these any more and they are not used as context: End session now commits a summary and the
conversation's resolution to the user's contexts and goals (app/session_commit.py). The records stay
viewable, deletable and exportable, with their evidence.
"""
from app import db

MEMORY_KINDS = ("pattern", "preference", "helpful_strategy", "unhelpful_strategy", "next_step")
PROGRESS_KINDS = ("progress", "setback")
SESSION_ONLY_NOTE = "From a session-only chat; the source is not kept."
SOURCE_DELETED_NOTE = "Source chat deleted."


# ---------------------------------------------------------------- approved memory

def list_memories(conn, active_only=True):
    sql = "SELECT * FROM memories" + (" WHERE active = 1" if active_only else "") + \
          " ORDER BY confirmed_utc DESC, rowid DESC"
    return [dict(r) for r in conn.execute(sql)]


def add_memory(conn, kind, text, origin="user_entry", goal_id=None):
    if kind not in MEMORY_KINDS:
        raise ValueError(f"unknown memory kind: {kind}")
    text = (text or "").strip()
    if not text:
        raise ValueError("memory text is empty")
    mid = db.new_id()
    with conn:
        conn.execute("INSERT INTO memories(id, kind, text, origin, goal_id, confirmed_utc) VALUES(?,?,?,?,?,?)",
                     (mid, kind, text, origin, goal_id, db.utc_now()))
    return mid


def update_memory_text(conn, memory_id, text):
    """A direct user edit counts as an explicit save; the version increases."""
    text = (text or "").strip()
    if not text:
        raise ValueError("memory text is empty")
    with conn:
        conn.execute("UPDATE memories SET text = ?, version = version + 1, confirmed_utc = ? WHERE id = ?",
                     (text, db.utc_now(), memory_id))


def set_memory_active(conn, memory_id, active):
    with conn:
        conn.execute("UPDATE memories SET active = ? WHERE id = ?", (1 if active else 0, memory_id))


def delete_memory(conn, memory_id):
    with conn:
        conn.execute("DELETE FROM evidence WHERE record_id = ?", (memory_id,))
        conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))


def evidence_for(conn, record_id):
    return [dict(r) for r in conn.execute("SELECT * FROM evidence WHERE record_id = ? ORDER BY rowid",
                                          (record_id,))]
