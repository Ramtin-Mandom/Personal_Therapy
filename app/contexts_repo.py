"""Reusable contexts: named, editable documents the user can attach to sessions and goals.

Each edit raises the context's version. A proposal made against an older version is a conflict and is
never applied over a newer edit (see `update_context(expected_version=...)` and `apply_change`).
Functions without a leading underscore commit their own transaction; the `_` variants run inside the
caller's transaction (used by the review commit).
"""
import sqlite3

from app import db

CHANGES = ("append", "replace")


class ContextConflict(Exception):
    """The context changed since a proposal was made, or the passage to replace is gone."""


class ContextInUse(Exception):
    """Deleting the context would leave an active goal without any context."""


def _clean_name(name):
    name = (name or "").strip()
    if not name:
        raise ValueError("A context needs a name")
    return name[:80]


def create_context(conn, name, body=""):
    with conn:
        return _insert_context(conn, name, body)


def _insert_context(conn, name, body=""):
    name = _clean_name(name)
    cid, now = db.new_id(), db.utc_now()
    try:
        conn.execute("INSERT INTO contexts(id, name, body, version, created_utc, updated_utc) VALUES(?,?,?,?,?,?)",
                     (cid, name, (body or "").strip(), 1, now, now))
    except sqlite3.IntegrityError:
        raise ValueError(f"A context named “{name}” already exists") from None
    return cid


def get_context(conn, context_id):
    row = conn.execute("SELECT * FROM contexts WHERE id = ?", (context_id,)).fetchone()
    return dict(row) if row else None


def list_contexts(conn):
    return [dict(r) for r in conn.execute("SELECT * FROM contexts ORDER BY name COLLATE NOCASE")]


def get_many(conn, context_ids):
    """The contexts with these IDs, in the given order, skipping any that were deleted."""
    found = {c["id"]: c for c in (get_context(conn, i) for i in context_ids) if c}
    return [found[i] for i in context_ids if i in found]


def update_context(conn, context_id, name=None, body=None, expected_version=None):
    """Edits a context and returns its new version. With `expected_version`, refuses (ContextConflict)
    when someone else changed it first."""
    with conn:
        return _update_context(conn, context_id, name, body, expected_version)


def _update_context(conn, context_id, name=None, body=None, expected_version=None):
    row = conn.execute("SELECT version FROM contexts WHERE id = ?", (context_id,)).fetchone()
    if row is None:
        raise ContextConflict("this context was deleted")
    if expected_version is not None and row["version"] != expected_version:
        raise ContextConflict("this context was edited after the proposal was made")
    sets, params = ["version = version + 1", "updated_utc = ?"], [db.utc_now()]
    if name is not None:
        sets.append("name = ?")
        params.append(_clean_name(name))
    if body is not None:
        sets.append("body = ?")
        params.append(body.strip())
    try:
        conn.execute(f"UPDATE contexts SET {', '.join(sets)} WHERE id = ?", params + [context_id])
    except sqlite3.IntegrityError:
        raise ValueError(f"A context named “{name.strip()}” already exists") from None
    return row["version"] + 1


def apply_change(body, change, text, replaces=""):
    """The body after a proposed change. `append` adds a paragraph; `replace` swaps one exact passage
    that must occur exactly once (otherwise ContextConflict, so the user reviews it by hand)."""
    if change not in CHANGES:
        raise ValueError(f"unknown change {change!r}")
    text = (text or "").strip()
    if not text:
        raise ValueError("the proposed text is empty")
    body = body or ""
    if change == "append":
        return f"{body.rstrip()}\n\n{text}" if body.strip() else text
    replaces = (replaces or "").strip()
    if not replaces or body.count(replaces) != 1:
        raise ContextConflict("the passage to replace is no longer in this context")
    return body.replace(replaces, text, 1)


def deletion_preview(conn, context_id):
    """Goals linked to this context. `blocking` lists active or paused goals for which it is the only
    context; they must be linked elsewhere before the context can be deleted."""
    rows = [dict(r) for r in conn.execute(
        "SELECT g.*, (SELECT COUNT(*) FROM goal_contexts x WHERE x.goal_id = g.id) AS n_contexts "
        "FROM goals g JOIN goal_contexts gc ON gc.goal_id = g.id WHERE gc.context_id = ? ORDER BY g.text",
        (context_id,))]
    blocking = [g for g in rows if g["n_contexts"] == 1 and g["status"] in ("active", "paused")]
    return {"goals": rows, "blocking": blocking}


def delete_context(conn, context_id):
    """Deletes the context and its goal links. Goals, milestones and notes stay. Sessions that had it
    selected simply stop including it. Anything already sent to a provider is not affected."""
    blocking = deletion_preview(conn, context_id)["blocking"]
    if blocking:
        raise ContextInUse("link these goals to another context first: " + ", ".join(g["text"] for g in blocking))
    with conn:
        conn.execute("DELETE FROM contexts WHERE id = ?", (context_id,))
