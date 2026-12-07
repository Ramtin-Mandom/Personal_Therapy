"""Structured proposals from an answer: context updates, new goals, goal changes, milestone updates, notes and
goal actions.

Model output is only ever a proposal. `parse_proposals` keeps a proposal only when it names a label the app
actually gave the model (C1, G1, M1, ...) and has the fields its kind needs. Nothing is persisted until the
user approves, and `apply` then writes it once (a proposal ID can only be applied once, so a retried approval
cannot duplicate it).
"""
import json

from app import contexts_repo, db, goals_repo

KINDS = ("context_update", "goal_new", "goal_update", "milestone_status", "goal_note",
         "goal_status", "goal_complete", "goal_delete")
# Only kept when the user asked for a change to their goals (the router's "goals" route): a model can't pause,
# close, complete or delete a goal, reopen a milestone or add to a context on its own initiative.
REQUEST_ONLY_KINDS = ("goal_status", "goal_complete", "goal_delete", "context_update")
GOAL_STATUSES = ("active", "paused", "closed")
# Chat cards that are not changes: a notice ("the answer didn't include the change you asked for").
CARD_KINDS = ("notice", "choose")
# A message for Dot (app/dot_flow.py): sent to Slack, never applied to the database.
DOT_KIND = "dot_message"
NOTE_KINDS = ("note", "progress", "setback")
MAX_PROPOSALS = 4
STATUSES = ("pending", "accepted", "dismissed", "in_review")
REQUESTED = "You asked for this."


class ProposalError(ValueError):
    """The answer itself is unusable (as opposed to one bad proposal, which is dropped)."""


def _s(value, limit):
    return str(value or "").strip()[:limit]


def parse_proposals(items, labels, requested=False):
    """Returns [ {kind, payload, reason} ], at most MAX_PROPOSALS, without duplicates. `requested`: the user
    asked for a change to their goals, so the request-only kinds are allowed too."""
    out, seen = [], set()
    for raw in items or []:
        if len(out) >= MAX_PROPOSALS:
            break
        p = _validate(raw, labels, requested) if isinstance(raw, dict) else None
        if p is None:
            continue
        key = (p["kind"], json.dumps(p["payload"], sort_keys=True))
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def _label(labels, name, kind):
    v = labels.get(_s(name, 10).upper())
    return v if v and v.get("type") == kind else None


def _validate(raw, labels, requested=False):
    kind = raw.get("kind")
    reason = _s(raw.get("reason"), 300)
    text = _s(raw.get("text"), 1200)
    if kind in REQUEST_ONLY_KINDS:
        return _requested(kind, raw, labels, text) if requested else None
    if kind == "goal_new":
        title = _s(raw.get("title"), 200)
        if not title:
            return None
        ctx_ids = []
        for name in raw.get("contexts") or []:
            c = _label(labels, name, "context")
            if c and c["id"] not in ctx_ids:
                ctx_ids.append(c["id"])
        milestones = []
        for m in (raw.get("milestones") or [])[:8]:
            if isinstance(m, dict) and _s(m.get("title"), 200):
                milestones.append({"title": _s(m.get("title"), 200), "criteria": _s(m.get("criteria"), 400)})
        return {"kind": kind, "reason": reason, "payload": {
            "title": title, "outcome": _s(raw.get("outcome"), 400), "context_ids": ctx_ids,
            "milestones": milestones, "reason": reason}}
    if kind == "goal_update":
        return _goal_update(raw, labels, reason)
    if kind == "milestone_status":
        m = _label(labels, raw.get("target"), "milestone")
        status = raw.get("status")
        if not m or status not in goals_repo.MILESTONE_STATUSES or status == m["status"]:
            return None
        if m["status"] == "met" and not requested:
            # A met milestone only reopens when the user asks; the model's report becomes a setback note.
            note = text or reason
            if not note:
                return None
            return {"kind": "goal_note", "reason": reason, "payload": {
                "goal_id": m["goal_id"], "note_kind": "setback", "text": note, "reason": reason}}
        return {"kind": kind, "reason": reason, "payload": {
            "milestone_id": m["id"], "goal_id": m["goal_id"], "status": status, "reason": reason}}
    if kind == "goal_note":
        g = _label(labels, raw.get("target"), "goal")
        note_kind = raw.get("note_kind")
        if not g or note_kind not in NOTE_KINDS or not text:
            return None
        return {"kind": kind, "reason": reason, "payload": {
            "goal_id": g["id"], "note_kind": note_kind, "text": text, "reason": reason}}
    return None


def _requested(kind, raw, labels, text):
    """A goal action or context addition the user asked for. Its card says so ("Your request")."""
    if kind == "context_update":
        ctx = _label(labels, raw.get("target"), "context")
        if not ctx or not text:
            return None
        return {"kind": kind, "reason": REQUESTED, "payload": {
            "context_id": ctx["id"], "base_version": ctx["version"], "change": "append", "text": text,
            "replaces": "", "reason": REQUESTED}}
    g = _label(labels, raw.get("target"), "goal")
    if not g:
        return None
    if kind == "goal_status":
        status = raw.get("status")
        if status not in GOAL_STATUSES or status == g.get("status"):
            return None
        return {"kind": kind, "reason": REQUESTED, "payload": {"goal_id": g["id"], "status": status,
                                                              "reason": REQUESTED}}
    return {"kind": kind, "reason": REQUESTED, "payload": {"goal_id": g["id"], "reason": REQUESTED}}


def _goal_update(raw, labels, reason):
    """A change to a goal the model was given (G1, ...): new title or outcome, and milestones to add, reword
    (an item whose "target" is one of this goal's milestone labels) or remove. None when nothing changes."""
    g = _label(labels, raw.get("target"), "goal")
    if not g:
        return None

    def mine(name):           # a milestone label of this goal, never another goal's
        m = _label(labels, name, "milestone")
        return m if m and m["goal_id"] == g["id"] else None

    remove = []
    for name in raw.get("remove") or []:
        m = mine(name)
        if m and m["id"] not in remove:
            remove.append(m["id"])
    add, edit = [], []
    for item in (raw.get("milestones") or [])[:8]:
        if not isinstance(item, dict):
            continue
        title = _s(item.get("title"), 200)
        criteria = _s(item.get("criteria"), 400)
        if _s(item.get("target"), 10):
            m = mine(item.get("target"))
            if m and m["id"] not in remove and (title or criteria) and \
                    all(e["milestone_id"] != m["id"] for e in edit):
                edit.append({"milestone_id": m["id"], "title": title, "criteria": criteria})
        elif title:
            add.append({"title": title, "criteria": criteria})
    title = _s(raw.get("title"), 200)
    outcome = _s(raw.get("outcome"), 400)
    if not (title or outcome or add or edit or remove):
        return None
    return {"kind": "goal_update", "reason": reason, "payload": {
        "goal_id": g["id"], "title": title, "outcome": outcome, "add": add, "edit": edit, "remove": remove,
        "reason": reason}}


# ---------------------------------------------------------------- applying an approved proposal

def apply(conn, kind, payload, proposal_id, origin, today):
    """Writes one approved proposal inside the caller's transaction and returns the record ID.
    Raises ContextConflict when a context changed since the proposal was made; ValueError when the
    proposal no longer fits (for example a goal with no context, or a deleted milestone)."""
    done = conn.execute("SELECT record_id FROM applied_proposals WHERE proposal_id = ?", (proposal_id,)).fetchone()
    if done:
        return done[0]
    if kind == "context_update":
        ctx = contexts_repo.get_context(conn, payload["context_id"])
        if ctx is None:
            raise contexts_repo.ContextConflict("this context was deleted")
        if ctx["version"] != payload["base_version"]:
            raise contexts_repo.ContextConflict("this context was edited after the proposal was made")
        body = contexts_repo.apply_change(ctx["body"], payload["change"], payload["text"], payload.get("replaces", ""))
        contexts_repo._update_context(conn, ctx["id"], body=body, expected_version=payload["base_version"])
        record = ctx["id"]
    elif kind == "goal_new":
        record = goals_repo._insert_goal(conn, payload["title"], payload.get("context_ids") or [],
                                         outcome=payload.get("outcome", ""), milestones=payload.get("milestones", []),
                                         origin=origin, proposal_id=proposal_id)
    elif kind == "goal_update":
        record = goals_repo._apply_goal_change(
            conn, payload["goal_id"], payload.get("title", ""), payload.get("outcome", ""), payload.get("add", []),
            payload.get("edit", []), payload.get("remove", []), origin, proposal_id)
    elif kind == "goal_status":
        goal = goals_repo.get_goal(conn, payload["goal_id"])
        if goal is None or goal["status"] == "completed":
            raise ValueError("this goal no longer exists" if goal is None else "this goal is already in Achievements")
        if payload["status"] not in GOAL_STATUSES:
            raise ValueError(f"unknown goal status {payload['status']!r}")
        conn.execute("UPDATE goals SET status = ?, pinned = CASE WHEN ? = 'active' THEN pinned ELSE 0 END, "
                     "updated_utc = ? WHERE id = ?", (payload["status"], payload["status"], db.utc_now(), goal["id"]))
        record = goal["id"]
    elif kind == "goal_complete":
        goal = goals_repo.get_goal(conn, payload["goal_id"])
        if goal is None or goal["status"] == "completed":
            raise ValueError("this goal no longer exists" if goal is None else "this goal is already in Achievements")
        if not goals_repo.progress_summary(conn, goal["id"])["all_met"]:
            raise ValueError("A goal can be completed once all of its milestones are met")
        now = db.utc_now()
        conn.execute("UPDATE goals SET status = 'completed', completed_utc = ?, pinned = 0, updated_utc = ? "
                     "WHERE id = ?", (now, now, goal["id"]))
        record = goal["id"]
    elif kind == "goal_delete":
        if goals_repo.get_goal(conn, payload["goal_id"]) is None:
            raise ValueError("this goal no longer exists")
        conn.execute("DELETE FROM evidence WHERE record_id IN (SELECT id FROM progress WHERE goal_id = ?)",
                     (payload["goal_id"],))
        conn.execute("DELETE FROM goals WHERE id = ?", (payload["goal_id"],))
        record = payload["goal_id"]
    elif kind == "milestone_status":
        if goals_repo.get_milestone(conn, payload["milestone_id"]) is None:
            raise ValueError("this milestone no longer exists")
        goals_repo._set_milestone_status(conn, payload["milestone_id"], payload["status"])
        record = payload["milestone_id"]
    elif kind == "goal_note":
        if goals_repo.get_goal(conn, payload["goal_id"]) is None:
            raise ValueError("this goal no longer exists")
        record = goals_repo._insert_note(conn, payload["goal_id"], payload["note_kind"], payload["text"], today,
                                         origin, proposal_id)
    else:
        raise ValueError(f"unknown proposal kind {kind!r}")
    conn.execute("INSERT INTO applied_proposals(proposal_id, kind, record_id, applied_utc) VALUES(?,?,?,?)",
                 (proposal_id, kind, record, db.utc_now()))
    return record


def apply_now(conn, kind, payload, proposal_id, origin, today):
    """`apply` in its own transaction: all of it is written, or none of it."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        record = apply(conn, kind, payload, proposal_id, origin, today)
        conn.execute("COMMIT")
        return record
    except Exception:
        conn.execute("ROLLBACK")
        raise


# ---------------------------------------------------------------- proposals waiting in a session

def save_chat_proposals(conn, session_id, turn_id, proposals):
    ids, now = [], db.utc_now()
    with conn:
        for p in proposals:
            pid = db.new_id()
            conn.execute("INSERT INTO chat_proposals(id, session_id, turn_id, kind, payload_json, status, created_utc) "
                         "VALUES(?,?,?,?,?, 'pending', ?)",
                         (pid, session_id, turn_id, p["kind"], json.dumps(p["payload"]), now))
            ids.append(pid)
    return ids


def list_chat_proposals(conn, session_id, statuses=None):
    query, params = "SELECT * FROM chat_proposals WHERE session_id = ?", [session_id]
    if statuses:
        query += f" AND status IN ({','.join('?' * len(statuses))})"
        params.extend(statuses)
    rows = conn.execute(query + " ORDER BY created_utc, rowid", params).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload_json"])} for r in rows]


def get_chat_proposal(conn, proposal_id):
    r = conn.execute("SELECT * FROM chat_proposals WHERE id = ?", (proposal_id,)).fetchone()
    return {**dict(r), "payload": json.loads(r["payload_json"])} if r else None


def update_chat_proposal(conn, proposal_id, status=None, payload=None):
    sets, params = [], []
    if status is not None:
        if status not in STATUSES:
            raise ValueError(status)
        sets += ["status = ?", "decided_utc = ?"]
        params += [status, db.utc_now() if status in ("accepted", "dismissed") else None]
    if payload is not None:
        sets.append("payload_json = ?")
        params.append(json.dumps(payload))
    if sets:
        with conn:
            conn.execute(f"UPDATE chat_proposals SET {', '.join(sets)} WHERE id = ?", params + [proposal_id])
