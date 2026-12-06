"""Scoped deletion of a chat and the records derived from it.

Before deleting, the user sees which summaries, drafts, memories and progress entries depend on
the chat. By default records whose only source is this chat are removed too. The user can keep
them as standalone confirmed records marked "Source chat deleted". Records that also cite other
chats keep those sources and lose only this chat's evidence.
"""
from app.memory_repo import SOURCE_DELETED_NOTE


def _derived(store, session_id):
    """Record IDs citing this session, split into (only this session, also other sources)."""
    cited = {r["record_id"] for r in store.execute("SELECT DISTINCT record_id FROM evidence WHERE session_id = ?",
                                                   (session_id,))}
    only, shared = [], []
    for rid in sorted(cited):
        other = store.execute("SELECT 1 FROM evidence WHERE record_id = ? AND (session_id IS NULL OR "
                              "session_id != ?) LIMIT 1", (rid, session_id)).fetchone()
        (shared if other else only).append(rid)
    return only, shared


def _describe(store, record_ids):
    out = []
    for rid in record_ids:
        m = store.execute("SELECT id, kind, text FROM memories WHERE id = ?", (rid,)).fetchone()
        if m:
            out.append({"id": m["id"], "type": "memory", "kind": m["kind"], "text": m["text"]})
            continue
        p = store.execute("SELECT id, kind, note FROM progress WHERE id = ?", (rid,)).fetchone()
        if p:
            out.append({"id": p["id"], "type": "progress", "kind": p["kind"], "text": p["note"]})
    return out


def preview(store, session_conn, session_id):
    """What deleting this chat affects. Session-only chats have no evidence links in the store."""
    s = session_conn.execute("SELECT title, summary FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if s is None:
        return None
    turns = session_conn.execute("SELECT COUNT(*) FROM turns WHERE session_id = ?", (session_id,)).fetchone()[0]
    drafts = session_conn.execute("SELECT COUNT(*) FROM review_drafts WHERE session_id = ?",
                                  (session_id,)).fetchone()[0]
    only, shared = _derived(store, session_id)
    return {"title": s["title"], "turns": turns, "has_summary": bool(s["summary"]), "drafts": drafts,
            "derived_only": _describe(store, only), "shared": _describe(store, shared)}


def delete_session(store, session_conn, session_id, keep_derived=False):
    """Deletes the chat (turns, drafts and summary cascade) and handles derived records."""
    only, shared = _derived(store, session_id)
    with store:
        for rid in only:
            if keep_derived:
                store.execute("UPDATE evidence SET session_id = NULL, turn_id = NULL, note = ? "
                              "WHERE record_id = ? AND session_id = ?", (SOURCE_DELETED_NOTE, rid, session_id))
            else:
                store.execute("DELETE FROM evidence WHERE record_id = ?", (rid,))
                store.execute("DELETE FROM memories WHERE id = ?", (rid,))
                store.execute("DELETE FROM progress WHERE id = ?", (rid,))
        for rid in shared:
            store.execute("DELETE FROM evidence WHERE record_id = ? AND session_id = ?", (rid, session_id))
        if store is session_conn:
            store.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    if store is not session_conn:
        with session_conn:
            session_conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
