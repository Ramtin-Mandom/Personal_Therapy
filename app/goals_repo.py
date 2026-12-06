"""Goals with linked contexts, milestones and dated notes.

A goal is stored once and linked to one or more contexts, so every context shows the same progress.
Progress is derived from milestones the user confirmed as met. Setbacks are notes; a met milestone only
reopens when the user changes it. A goal whose milestones are all met can be completed, which moves it
to Achievements (status 'completed').

Functions without a leading underscore commit their own transaction; the `_` variants run inside the
caller's transaction (used by the review commit and inline proposal approval).
"""
from datetime import date
from typing import List, Optional

from app import db

GOAL_STATUSES = ("active", "paused", "closed", "completed")
KINDS = ("note", "progress", "setback")          # note kinds; 'progress'/'setback' come from 0.1.0
MILESTONE_STATUSES = ("open", "met")
ORIGINS = ("user_entry", "user_statement", "model_inference")


# ---------------------------------------------------------------- goals

def create_goal(conn, text, context_ids, target="", target_date=None, pin=False, outcome="", milestones=(),
                origin="user_entry", proposal_id=None) -> str:
    """Creates a goal linked to existing contexts, with optional milestones ({"title", "criteria"})."""
    with conn:
        goal_id = _insert_goal(conn, text, context_ids, target, target_date, outcome, milestones, origin,
                               proposal_id)
    if pin:
        pin_goal(conn, goal_id)
    return goal_id


def _insert_goal(conn, text, context_ids, target="", target_date=None, outcome="", milestones=(),
                 origin="user_entry", proposal_id=None):
    text = (text or "").strip()
    if not text:
        raise ValueError("Goal text cannot be blank")
    _check_contexts(conn, context_ids)
    goal_id, now = db.new_id(), db.utc_now()
    conn.execute("INSERT INTO goals (id, text, outcome, target, target_date, status, pinned, created_utc, "
                 "updated_utc) VALUES (?, ?, ?, ?, ?, 'active', 0, ?, ?)",
                 (goal_id, text, (outcome or "").strip(), target, target_date, now, now))
    conn.executemany("INSERT INTO goal_contexts(goal_id, context_id) VALUES(?, ?)",
                     [(goal_id, c) for c in dict.fromkeys(context_ids)])
    for i, m in enumerate(milestones):
        _insert_milestone(conn, goal_id, m.get("title", ""), m.get("criteria", ""), i, origin,
                          f"{proposal_id}:{i}" if proposal_id else None)
    return goal_id


def _check_contexts(conn, context_ids):
    ids = list(dict.fromkeys(context_ids or []))
    if not ids:
        raise ValueError("A goal needs at least one context")
    found = {r[0] for r in conn.execute(f"SELECT id FROM contexts WHERE id IN ({','.join('?' * len(ids))})", ids)}
    if found != set(ids):
        raise ValueError("A linked context no longer exists")
    return ids


def get_goal(conn, goal_id) -> Optional[dict]:
    row = conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()
    return dict(row) if row else None


def list_goals(conn, include_closed=True) -> List[dict]:
    """Goals that are not yet achievements, pinned first. Closed goals are left out on request."""
    query = "SELECT * FROM goals WHERE status != 'completed'"
    if not include_closed:
        query += " AND status != 'closed'"
    query += " ORDER BY pinned DESC, updated_utc DESC, created_utc DESC"
    return [dict(r) for r in conn.execute(query)]


def list_achievements(conn) -> List[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM goals WHERE status = 'completed' ORDER BY completed_utc DESC, updated_utc DESC")]


def update_goal(conn, goal_id, **fields):
    allowed = {"text", "target", "target_date", "status", "outcome"}
    for key in fields:
        if key not in allowed:
            raise ValueError(f"Invalid field: {key}")
    updates, params = [], []
    for key, value in fields.items():
        if key in ("text", "outcome"):
            value = (value or "").strip()
            if key == "text" and not value:
                raise ValueError("Goal text cannot be blank")
        if key == "status" and value not in GOAL_STATUSES[:3]:
            raise ValueError(f"Invalid status: {value}")   # completion goes through complete_goal
        updates.append(f"{key} = ?")
        params.append(value)
    updates.append("updated_utc = ?")
    params.extend([db.utc_now(), goal_id])
    with conn:
        conn.execute(f"UPDATE goals SET {', '.join(updates)} WHERE id = ?", params)


def pin_goal(conn, goal_id):
    with conn:
        conn.execute("UPDATE goals SET pinned = 0")
        conn.execute("UPDATE goals SET pinned = 1, updated_utc = ? WHERE id = ? AND status != 'completed'",
                     (db.utc_now(), goal_id))


def get_pinned_goal(conn) -> Optional[dict]:
    row = conn.execute("SELECT * FROM goals WHERE pinned = 1 AND status = 'active' LIMIT 1").fetchone()
    return dict(row) if row else None


def delete_goal(conn, goal_id):
    with conn:
        conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))


def complete_goal(conn, goal_id):
    """Moves a goal to Achievements. Every milestone must be confirmed met, and there must be one."""
    summary = progress_summary(conn, goal_id)
    if not summary["all_met"]:
        raise ValueError("A goal can be completed once all of its milestones are met")
    now = db.utc_now()
    with conn:
        conn.execute("UPDATE goals SET status = 'completed', completed_utc = ?, pinned = 0, updated_utc = ? "
                     "WHERE id = ?", (now, now, goal_id))


# ---------------------------------------------------------------- contexts of a goal

def goal_context_ids(conn, goal_id) -> List[str]:
    return [r[0] for r in conn.execute(
        "SELECT gc.context_id FROM goal_contexts gc JOIN contexts c ON c.id = gc.context_id "
        "WHERE gc.goal_id = ? ORDER BY c.name COLLATE NOCASE", (goal_id,))]


def set_goal_contexts(conn, goal_id, context_ids):
    with conn:
        ids = _check_contexts(conn, context_ids)
        conn.execute("DELETE FROM goal_contexts WHERE goal_id = ?", (goal_id,))
        conn.executemany("INSERT INTO goal_contexts(goal_id, context_id) VALUES(?, ?)", [(goal_id, c) for c in ids])
        conn.execute("UPDATE goals SET updated_utc = ? WHERE id = ?", (db.utc_now(), goal_id))


def goals_for_contexts(conn, context_ids, include_completed=False) -> List[dict]:
    """Each goal linked to any of these contexts, once."""
    ids = list(dict.fromkeys(context_ids or []))
    if not ids:
        return []
    status = "" if include_completed else "AND g.status = 'active'"
    return [dict(r) for r in conn.execute(
        f"SELECT DISTINCT g.* FROM goals g JOIN goal_contexts gc ON gc.goal_id = g.id "
        f"WHERE gc.context_id IN ({','.join('?' * len(ids))}) {status} "
        f"ORDER BY g.pinned DESC, g.updated_utc DESC", ids)]


# ---------------------------------------------------------------- milestones

def add_milestone(conn, goal_id, title, criteria="", origin="user_entry") -> str:
    with conn:
        pos = conn.execute("SELECT COALESCE(MAX(position) + 1, 0) FROM milestones WHERE goal_id = ?",
                           (goal_id,)).fetchone()[0]
        return _insert_milestone(conn, goal_id, title, criteria, pos, origin)


def _insert_milestone(conn, goal_id, title, criteria="", position=0, origin="user_entry", proposal_id=None):
    title = (title or "").strip()
    if not title:
        raise ValueError("A milestone needs a title")
    mid, now = db.new_id(), db.utc_now()
    conn.execute("INSERT INTO milestones(id, goal_id, title, criteria, status, position, origin, proposal_id, "
                 "created_utc, updated_utc) VALUES(?,?,?,?, 'open', ?,?,?,?,?)",
                 (mid, goal_id, title[:200], (criteria or "").strip()[:400], position, origin, proposal_id, now, now))
    conn.execute("UPDATE goals SET updated_utc = ? WHERE id = ?", (now, goal_id))
    return mid


def get_milestone(conn, milestone_id) -> Optional[dict]:
    row = conn.execute("SELECT * FROM milestones WHERE id = ?", (milestone_id,)).fetchone()
    return dict(row) if row else None


def list_milestones(conn, goal_id) -> List[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM milestones WHERE goal_id = ? ORDER BY position, created_utc",
                                          (goal_id,))]


def update_milestone(conn, milestone_id, title=None, criteria=None):
    sets, params = ["updated_utc = ?"], [db.utc_now()]
    if title is not None:
        if not title.strip():
            raise ValueError("A milestone needs a title")
        sets.append("title = ?")
        params.append(title.strip()[:200])
    if criteria is not None:
        sets.append("criteria = ?")
        params.append(criteria.strip()[:400])
    with conn:
        conn.execute(f"UPDATE milestones SET {', '.join(sets)} WHERE id = ?", params + [milestone_id])


def set_milestone_status(conn, milestone_id, status):
    with conn:
        _set_milestone_status(conn, milestone_id, status)


def _set_milestone_status(conn, milestone_id, status):
    if status not in MILESTONE_STATUSES:
        raise ValueError(f"Invalid milestone status: {status}")
    now = db.utc_now()
    conn.execute("UPDATE milestones SET status = ?, met_utc = ?, updated_utc = ? WHERE id = ?",
                 (status, now if status == "met" else None, now, milestone_id))
    conn.execute("UPDATE goals SET updated_utc = ? WHERE id = (SELECT goal_id FROM milestones WHERE id = ?)",
                 (now, milestone_id))


def delete_milestone(conn, milestone_id):
    with conn:
        conn.execute("DELETE FROM milestones WHERE id = ?", (milestone_id,))


def _apply_goal_change(conn, goal_id, title="", outcome="", add=(), edit=(), remove=(), origin="user_entry",
                       proposal_id=None):
    """Changes an existing goal inside the caller's transaction: a new title or outcome (blank keeps the
    current one), milestones to add ({"title", "criteria"}), reword ({"milestone_id", "title", "criteria"};
    a blank field keeps its text) or remove (IDs). A reworded milestone keeps its met/open status.
    Raises ValueError when the goal was completed or deleted, or a milestone named here is gone."""
    goal = get_goal(conn, goal_id)
    if goal is None:
        raise ValueError("this goal no longer exists")
    if goal["status"] == "completed":
        raise ValueError("this goal is already in Achievements")
    own = {r[0] for r in conn.execute("SELECT id FROM milestones WHERE goal_id = ?", (goal_id,))}
    named = [e["milestone_id"] for e in edit] + list(remove)
    if any(mid not in own for mid in named):
        raise ValueError("a milestone in this change no longer exists")
    now = db.utc_now()
    sets, params = ["updated_utc = ?"], [now]
    if (title or "").strip():
        sets.append("text = ?")
        params.append(title.strip()[:200])
    if (outcome or "").strip():
        sets.append("outcome = ?")
        params.append(outcome.strip()[:400])
    conn.execute(f"UPDATE goals SET {', '.join(sets)} WHERE id = ?", params + [goal_id])
    for e in edit:
        if e["milestone_id"] in remove:
            continue
        conn.execute("UPDATE milestones SET title = COALESCE(NULLIF(?, ''), title), "
                     "criteria = COALESCE(NULLIF(?, ''), criteria), updated_utc = ? WHERE id = ?",
                     ((e.get("title") or "").strip()[:200], (e.get("criteria") or "").strip()[:400], now,
                      e["milestone_id"]))
    if remove:
        conn.executemany("DELETE FROM milestones WHERE id = ?", [(mid,) for mid in remove])
    pos = conn.execute("SELECT COALESCE(MAX(position) + 1, 0) FROM milestones WHERE goal_id = ?",
                       (goal_id,)).fetchone()[0]
    for i, m in enumerate(add):
        _insert_milestone(conn, goal_id, m.get("title", ""), m.get("criteria", ""), pos + i, origin,
                          f"{proposal_id}:add{i}" if proposal_id else None)
    return goal_id


def milestone_label(met, total):
    if total == 0:
        return "No milestones set"
    return f"{met} of {total} milestone{'' if total == 1 else 's'} met"


def progress_summary(conn, goal_id) -> dict:
    met, total = conn.execute("SELECT COALESCE(SUM(status = 'met'), 0), COUNT(*) FROM milestones WHERE goal_id = ?",
                              (goal_id,)).fetchone()
    return {"met": met, "total": total, "all_met": total > 0 and met == total, "label": milestone_label(met, total)}


# ---------------------------------------------------------------- dated notes

def add_progress(conn, goal_id, kind, note, entry_date, origin="user_entry", proposal_id=None) -> str:
    """Adds a dated note on a goal. `kind` is 'note', 'progress' or 'setback'."""
    with conn:
        return _insert_note(conn, goal_id, kind, note, entry_date, origin, proposal_id)


def _insert_note(conn, goal_id, kind, note, entry_date, origin="user_entry", proposal_id=None):
    if kind not in KINDS:
        raise ValueError(f"Kind must be one of {KINDS}")
    if origin not in ORIGINS:
        raise ValueError(f"Origin must be one of {ORIGINS}")
    note = (note or "").strip()
    if not note:
        raise ValueError("Note cannot be blank")
    if len(entry_date) != 10 or not date.fromisoformat(entry_date):
        raise ValueError("entry_date must be YYYY-MM-DD")
    pid, now = db.new_id(), db.utc_now()
    conn.execute("INSERT INTO progress (id, goal_id, kind, note, entry_date, origin, proposal_id, created_utc) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (pid, goal_id, kind, note, entry_date, origin, proposal_id, now))
    conn.execute("UPDATE goals SET updated_utc = ? WHERE id = ?", (now, goal_id))
    return pid


def list_progress(conn, goal_id=None, limit=None) -> List[dict]:
    query, params = "SELECT * FROM progress", []
    if goal_id:
        query += " WHERE goal_id = ?"
        params.append(goal_id)
    query += " ORDER BY entry_date DESC, created_utc DESC, rowid DESC"
    if limit is not None:
        query += " LIMIT ?"
        params.append(limit)
    return [dict(r) for r in conn.execute(query, params)]


def delete_progress(conn, progress_id):
    with conn:
        conn.execute("DELETE FROM progress WHERE id = ?", (progress_id,))
