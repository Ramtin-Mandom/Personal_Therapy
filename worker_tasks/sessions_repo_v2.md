Write the Python module `app/sessions_repo.py`: storage functions for sessions and turns. 

Every function takes an open sqlite3 connection `conn` first (its row_factory is sqlite3.Row). Functions
that write wrap their statements in `with conn:` so they commit. Functions that return rows return plain
`dict(row)` objects (or None / lists of dicts). Use only parameterised SQL (`?` placeholders).

PERSISTENCE = ("saved", "session_only"); STATES = ("draft", "open", "ended", "reviewed");
ROLES = ("user", "assistant", "journal"); DELIVERIES = ("pending", "answered", "unanswered", "stopped", "reply", "journal")
Raise ValueError for a value not in these tuples before touching the database.

1. `create_session(conn, title, persistence) -> str`: insert with id=db.new_id(), state "draft", revision 0,
   created_utc = updated_utc = db.utc_now(); other columns use their defaults. Return the id.
2. `get_session(conn, session_id) -> dict | None`.
3. `list_sessions(conn) -> list[dict]`: all sessions ordered by updated_utc DESC, then created_utc DESC.
4. `titles(conn) -> list[str]`: every session title.
5. `rename_session(conn, session_id, title)`: strip the title; blank raises ValueError. Does not change updated_utc.
6. `set_draft(conn, session_id, text)`: set draft_text (does not change updated_utc).
7. `update_settings(conn, session_id, feeling, depth, approach)`: set those three columns (feeling may be None).
8. `set_state(conn, session_id, state)`.
9. `bump_revision(conn, session_id) -> int`: add 1 to revision and return the new value.
10. `add_turn(conn, session_id, role, text, settings_json, delivery) -> str`: in one transaction,
    seq = 1 + the current MAX(seq) for the session (1 if none); insert the turn with id=db.new_id() and
    created_utc=db.utc_now(); set the session's updated_utc to the same time and, if its state is "draft",
    change it to "open". Return the turn id.
11. `set_turn_delivery(conn, turn_id, delivery)`.
12. `list_turns(conn, session_id) -> list[dict]`: ordered by seq.
13. `discard_if_empty(conn, session_id) -> bool`: if the session has no turns and its draft_text is empty
    after strip(), delete it and return True; otherwise return False.

The module `app/db.py` already provides `db.utc_now() -> str` (current UTC time, ISO 8601) and `db.new_id() -> str` (32 hex characters). Import it with `from app import db`. The relevant tables:

CREATE TABLE IF NOT EXISTS sessions(
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    persistence TEXT NOT NULL CHECK(persistence IN ('saved', 'session_only')),
    state TEXT NOT NULL CHECK(state IN ('draft', 'open', 'ended', 'reviewed')),
    revision INTEGER NOT NULL DEFAULT 0,
    feeling TEXT,
    depth TEXT NOT NULL DEFAULT 'standard',
    approach TEXT NOT NULL DEFAULT 'supportive',
    draft_text TEXT NOT NULL DEFAULT '',
    summary TEXT,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS turns(
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'journal')),
    text TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    settings_json TEXT NOT NULL,
    delivery TEXT NOT NULL CHECK(delivery IN
        ('pending', 'answered', 'unanswered', 'stopped', 'reply', 'journal')),
    UNIQUE(session_id, seq)
);
