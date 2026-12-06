Write the Python module `app/export_data.py` with one function that reads records from the reflection database
(schema in `app/db.py`, shown) into plain Python data for an export. Read-only: no writes, no commits.

`collect(conn) -> dict` where conn is an sqlite3 connection with row_factory sqlite3.Row. Return
{"sessions": [...], "goals": [...], "memories": [...]}:

- "sessions": every session ordered by created_utc DESC. Each is a dict with exactly the keys
  id, title, persistence, state, feeling, depth, approach, summary, created_utc, updated_utc
  (NOT draft_text or revision), plus "turns": that session's turns ordered by seq, each a dict with exactly
  the keys id, role, text, created_utc.
- "goals": every goal ordered by created_utc ASC, each with all goal columns
  (id, text, target, target_date, status, pinned, created_utc, updated_utc) plus "progress": that goal's
  progress rows ordered by entry_date DESC then created_utc DESC, each a dict with keys
  id, kind, note, entry_date, origin, created_utc.
- "memories": only active memories (active = 1), ordered by confirmed_utc DESC, each a dict with keys
  id, kind, text, origin, goal_id, confirmed_utc, version, plus "evidence": the evidence rows whose record_id
  is the memory id, ordered by rowid, each a dict with exactly the keys session_id, turn_id, speaker, note.

Use explicit column lists in SELECT statements and `dict(row)` to build the dicts.
