Write the Python module `app/goals_repo.py`: storage functions for goals and dated progress/setback entries.


Every function takes an open sqlite3 connection `conn` first (row_factory is sqlite3.Row). Writing functions
use `with conn:` so they commit. Return plain `dict(row)` objects. Only parameterised SQL.
GOAL_STATUSES = ("active", "paused", "closed"); KINDS = ("progress", "setback");
ORIGINS = ("user_entry", "user_statement", "model_inference").

1. `create_goal(conn, text, target="", target_date=None, pin=False) -> str`: text is stripped; blank raises
   ValueError. Insert with status "active", pinned 0, created_utc = updated_utc = db.utc_now(). If pin is True,
   call pin_goal for the new goal. Return the id.
2. `get_goal(conn, goal_id) -> dict | None`.
3. `list_goals(conn, include_closed=True) -> list[dict]`: ordered by pinned DESC, then updated_utc DESC,
   then created_utc DESC. With include_closed=False leave out status "closed".
4. `update_goal(conn, goal_id, **fields)`: allowed keys are text, target, target_date, status. Any other key
   raises ValueError; status not in GOAL_STATUSES raises ValueError; text is stripped and blank raises
   ValueError. Also sets updated_utc = db.utc_now().
5. `pin_goal(conn, goal_id)`: in one transaction set pinned = 0 on every goal, then pinned = 1 and
   updated_utc = now on this goal.
6. `get_pinned_goal(conn) -> dict | None`: the goal with pinned = 1, if any.
7. `delete_goal(conn, goal_id)`: delete the goal (its progress rows are removed by ON DELETE CASCADE).
8. `add_progress(conn, goal_id, kind, note, entry_date, origin="user_entry", proposal_id=None) -> str`:
   kind must be in KINDS and origin in ORIGINS; note is stripped and blank raises ValueError; entry_date must
   be an ISO date string "YYYY-MM-DD" (check with `datetime.date.fromisoformat` and also require len == 10;
   otherwise ValueError). Insert with id=db.new_id() and created_utc=db.utc_now(). Return the id.
9. `list_progress(conn, goal_id=None, limit=None) -> list[dict]`: entries for one goal, or for all goals when
   goal_id is None, ordered by entry_date DESC then created_utc DESC (then rowid DESC as a final tiebreak);
   if limit is given, return at most that many.
10. `delete_progress(conn, progress_id)`.

The module `app/db.py` already provides `db.utc_now() -> str` (current UTC time, ISO 8601) and `db.new_id() -> str` (32 hex characters). Import it with `from app import db`. The relevant tables:

CREATE TABLE IF NOT EXISTS goals(
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    target_date TEXT,
    status TEXT NOT NULL CHECK(status IN ('active', 'paused', 'closed')),
    pinned INTEGER NOT NULL DEFAULT 0,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS progress(
    id TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('progress', 'setback')),
    note TEXT NOT NULL,
    entry_date TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('user_entry', 'user_statement', 'model_inference')),
    proposal_id TEXT UNIQUE,
    created_utc TEXT NOT NULL
);
