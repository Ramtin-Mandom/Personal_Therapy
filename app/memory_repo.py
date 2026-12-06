"""Approved memory, review drafts and the atomic end-of-session review commit.

Nothing reaches approved memory except through `commit_review` (a user's Finish review) or a
direct user entry. The same commit applies approved context updates, new goals, milestone updates
and goal notes (app/proposals.py), all in one transaction. Discarded and undecided proposals never enter retrieval.
"""
from app import db
from app import proposals as proposals_mod
from app.contexts_repo import ContextConflict
from app.review_parse import proposals_from_json, proposals_to_json

MEMORY_KINDS = ("pattern", "preference", "helpful_strategy", "unhelpful_strategy", "next_step")
PROGRESS_KINDS = ("progress", "setback")
SESSION_ONLY_NOTE = "From a session-only chat; the source is not kept."
SOURCE_DELETED_NOTE = "Source chat deleted."


class ReviewConflict(Exception):
    """The session changed since the draft was made; the review must reopen against the latest text."""


# ---------------------------------------------------------------- approved memory

def list_memories(conn, active_only=True):
    sql = "SELECT * FROM memories" + (" WHERE active = 1" if active_only else "") + \
          " ORDER BY confirmed_utc DESC, rowid DESC"
    return [dict(r) for r in conn.execute(sql)]


def latest_next_step(conn):
    row = conn.execute("SELECT * FROM memories WHERE active = 1 AND kind = 'next_step' "
                       "ORDER BY confirmed_utc DESC, rowid DESC LIMIT 1").fetchone()
    return dict(row) if row else None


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


# ---------------------------------------------------------------- review drafts

def save_review_draft(conn, session_id, revision, summary, proposals):
    """Persists the draft (and every later edit) before it is shown, keyed by session revision."""
    with conn:
        conn.execute(
            "INSERT INTO review_drafts(session_id, revision, status, summary, proposals_json, updated_utc) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(session_id, revision) DO UPDATE SET summary = excluded.summary, "
            "proposals_json = excluded.proposals_json, updated_utc = excluded.updated_utc "
            "WHERE review_drafts.status = 'pending'",
            (session_id, revision, "pending", summary, proposals_to_json(proposals), db.utc_now()))


def get_review_draft(conn, session_id, revision):
    row = conn.execute("SELECT * FROM review_drafts WHERE session_id = ? AND revision = ?",
                       (session_id, revision)).fetchone()
    if not row:
        return None
    return {"revision": row["revision"], "status": row["status"], "summary": row["summary"],
            "proposals": proposals_from_json(row["proposals_json"])}


def supersede_drafts(conn, session_id):
    with conn:
        conn.execute("UPDATE review_drafts SET status = 'superseded' WHERE session_id = ? AND status = 'pending'",
                     (session_id,))


# ---------------------------------------------------------------- atomic commit

def _turn_speakers(session_conn, session_id):
    return {r["id"]: r["role"] for r in session_conn.execute("SELECT id, role FROM turns WHERE session_id = ?",
                                                              (session_id,))}


def _insert_evidence(conn, record_id, proposal, speakers, session_id, session_only):
    for turn_id in proposal.source_turn_ids:
        role = speakers.get(turn_id, "unknown")
        speaker = "user" if role in ("user", "journal") else "reflection"
        if session_only:
            conn.execute("INSERT INTO evidence(record_id, session_id, turn_id, speaker, note) VALUES(?,?,?,?,?)",
                         (record_id, None, None, speaker, SESSION_ONLY_NOTE))
        else:
            conn.execute("INSERT INTO evidence(record_id, session_id, turn_id, speaker, note) VALUES(?,?,?,?,?)",
                         (record_id, session_id, turn_id, speaker, ""))


def commit_review(store, session_conn, session_id, revision, summary, proposals, today):
    """Commits a finished review in one transaction on the store.

    `store` is the on-disk database (goals and memory). `session_conn` holds the session: the same
    connection for saved chats, the in-memory database for session-only chats. Every proposal must be
    decided. Approved memory kinds become memories; approved progress/setback items become dated entries
    on their goal. Re-running a commit that already happened returns the committed result once
    (proposal IDs are unique). Returns {"memories": n, "progress": n, "replayed": bool}.
    """
    session = session_conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if session is None:
        raise ReviewConflict("session no longer exists")
    if session["state"] == "reviewed":
        draft = get_review_draft(session_conn, session_id, revision)
        if draft and draft["status"] == "committed":
            return {"memories": 0, "progress": 0, "replayed": True}
    if session["state"] != "ended" or session["revision"] != revision:
        raise ReviewConflict("the session changed since this draft was made")
    undecided = [p for p in proposals if p.decision == "undecided"]
    if undecided:
        raise ValueError(f"{len(undecided)} proposals still need a decision")
    approved = [p for p in proposals if p.decision == "approved"]
    for p in approved:
        if p.kind in PROGRESS_KINDS and not p.goal_id:
            raise ValueError("a progress or setback item needs a goal")
        if p.kind == "goal_new" and not p.payload.get("context_ids"):
            raise ValueError("a new goal needs at least one context")

    session_only = session["persistence"] == "session_only"
    speakers = _turn_speakers(session_conn, session_id)
    now = db.utc_now()
    counts = {"memories": 0, "progress": 0, "replayed": False}
    same_db = store is session_conn
    try:
        store.execute("BEGIN IMMEDIATE")
        for p in approved:
            if p.kind in MEMORY_KINDS:
                cur = store.execute(
                    "INSERT OR IGNORE INTO memories(id, kind, text, origin, goal_id, proposal_id, confirmed_utc) "
                    "VALUES(?,?,?,?,?,?,?)", (db.new_id(), p.kind, p.text, p.origin, p.goal_id, p.id, now))
                if cur.rowcount:
                    rid = store.execute("SELECT id FROM memories WHERE proposal_id = ?", (p.id,)).fetchone()["id"]
                    _insert_evidence(store, rid, p, speakers, session_id, session_only)
                    counts["memories"] += 1
            elif p.kind in proposals_mod.KINDS:
                try:
                    rid = proposals_mod.apply(store, p.kind, p.payload, p.id, p.origin, today)
                except ContextConflict as e:
                    raise ReviewConflict(f"{e}. Review it against the current version.") from e
                if p.kind == "goal_note" and store.execute("SELECT 1 FROM evidence WHERE record_id = ?",
                                                           (rid,)).fetchone() is None:
                    _insert_evidence(store, rid, p, speakers, session_id, session_only)
                counts["structured"] = counts.get("structured", 0) + 1
            else:
                cur = store.execute(
                    "INSERT OR IGNORE INTO progress(id, goal_id, kind, note, entry_date, origin, proposal_id, "
                    "created_utc) VALUES(?,?,?,?,?,?,?,?)",
                    (db.new_id(), p.goal_id, p.kind, p.text, today, p.origin, p.id, now))
                if cur.rowcount:
                    rid = store.execute("SELECT id FROM progress WHERE proposal_id = ?", (p.id,)).fetchone()["id"]
                    _insert_evidence(store, rid, p, speakers, session_id, session_only)
                    counts["progress"] += 1
                    store.execute("UPDATE goals SET updated_utc = ? WHERE id = ?", (now, p.goal_id))
        if same_db:
            _close_session(store, session_id, revision, summary, proposals)
        store.execute("COMMIT")
    except Exception:
        store.execute("ROLLBACK")
        raise
    if not same_db:
        with session_conn:
            _close_session(session_conn, session_id, revision, summary, proposals)
    return counts


def _close_session(conn, session_id, revision, summary, proposals):
    """Marks the session reviewed and remembers the last turn this review covered. A session continued
    after an earlier review keeps that summary, with this one added after it."""
    earlier = conn.execute("SELECT summary FROM sessions WHERE id = ?", (session_id,)).fetchone()["summary"]
    combined = "\n\n".join(p for p in ((earlier or "").strip(), summary.strip()) if p) or None
    conn.execute("UPDATE sessions SET state = 'reviewed', summary = ?, committed_seq = "
                 "(SELECT COALESCE(MAX(seq), 0) FROM turns WHERE session_id = ?) WHERE id = ?",
                 (combined, session_id, session_id))
    conn.execute("INSERT INTO review_drafts(session_id, revision, status, summary, proposals_json, updated_utc) "
                 "VALUES(?,?,?,?,?,?) ON CONFLICT(session_id, revision) DO UPDATE SET status = 'committed', "
                 "summary = excluded.summary, proposals_json = excluded.proposals_json, "
                 "updated_utc = excluded.updated_utc",
                 (session_id, revision, "committed", summary, proposals_to_json(proposals), db.utc_now()))
