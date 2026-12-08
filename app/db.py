"""SQLite schema and connections for the reflection database.

Only the application controller opens these connections. Saved sessions, goals, contexts and
approved memory live in the on-disk database. Session-only chats use an in-memory
database with the same schema, so they disappear when the app closes. That includes their
pending proposals and provider conversation ID. The `redactions` table holds placeholders that earlier
versions wrote before a remote send; nothing writes it now, and it is deleted with its session.

Schema changes: raise SCHEMA_VERSION, change SCHEMA so a fresh database is created at the new
version, and add a `_migrate_<n>` step to MIGRATIONS that upgrades the previous version in place.
"""
import os
import sqlite3
import uuid
from datetime import datetime, timezone

SCHEMA_VERSION = 5


class SchemaTooNew(RuntimeError):
    """The database was written by a newer version of the app."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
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
    updated_utc TEXT NOT NULL,
    route TEXT NOT NULL DEFAULT 'local',
    provider TEXT,
    provider_conversation TEXT,
    provider_state TEXT NOT NULL DEFAULT 'none',
    context_ids TEXT NOT NULL DEFAULT '[]',
    consent_json TEXT NOT NULL DEFAULT '{}',
    committed_seq INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'formal' CHECK(mode IN ('formal', 'yapping')),
    yap_style TEXT NOT NULL DEFAULT 'explore'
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
    route TEXT NOT NULL DEFAULT 'local',
    outbound_text TEXT,
    remote_state TEXT NOT NULL DEFAULT '',
    UNIQUE(session_id, seq)
);
CREATE TABLE IF NOT EXISTS review_drafts(
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'superseded', 'committed')),
    summary TEXT NOT NULL,
    proposals_json TEXT NOT NULL,
    updated_utc TEXT NOT NULL,
    PRIMARY KEY(session_id, revision)
);
CREATE TABLE IF NOT EXISTS goals(
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    outcome TEXT NOT NULL DEFAULT '',
    target TEXT NOT NULL DEFAULT '',
    target_date TEXT,
    status TEXT NOT NULL CHECK(status IN ('active', 'paused', 'closed', 'completed')),
    pinned INTEGER NOT NULL DEFAULT 0,
    completed_utc TEXT,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS progress(
    id TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('note', 'progress', 'setback')),
    note TEXT NOT NULL,
    entry_date TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('user_entry', 'user_statement', 'model_inference')),
    proposal_id TEXT UNIQUE,
    created_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memories(
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN
        ('pattern', 'preference', 'helpful_strategy', 'unhelpful_strategy', 'next_step')),
    text TEXT NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('user_entry', 'user_statement', 'model_inference')),
    goal_id TEXT REFERENCES goals(id) ON DELETE SET NULL,
    tags TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    version INTEGER NOT NULL DEFAULT 1,
    proposal_id TEXT UNIQUE,
    confirmed_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evidence(
    record_id TEXT NOT NULL,
    session_id TEXT,
    turn_id TEXT,
    speaker TEXT,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS evidence_record ON evidence(record_id);
CREATE INDEX IF NOT EXISTS evidence_session ON evidence(session_id);
CREATE TABLE IF NOT EXISTS prefs(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
""" + """
CREATE TABLE IF NOT EXISTS contexts(
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    body TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goal_contexts(
    goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    context_id TEXT NOT NULL REFERENCES contexts(id) ON DELETE CASCADE,
    PRIMARY KEY(goal_id, context_id)
);
CREATE INDEX IF NOT EXISTS goal_contexts_context ON goal_contexts(context_id);
CREATE TABLE IF NOT EXISTS milestones(
    id TEXT PRIMARY KEY,
    goal_id TEXT NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    criteria TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN ('open', 'met')),
    position INTEGER NOT NULL DEFAULT 0,
    met_utc TEXT,
    origin TEXT NOT NULL DEFAULT 'user_entry',
    proposal_id TEXT UNIQUE,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS milestones_goal ON milestones(goal_id);
CREATE TABLE IF NOT EXISTS applied_proposals(
    proposal_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    record_id TEXT,
    applied_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_proposals(
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    turn_id TEXT,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'accepted', 'dismissed', 'in_review')),
    created_utc TEXT NOT NULL,
    decided_utc TEXT
);
CREATE INDEX IF NOT EXISTS chat_proposals_session ON chat_proposals(session_id);
CREATE TABLE IF NOT EXISTS session_commits(
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    summary TEXT NOT NULL,
    record_json TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    undone_utc TEXT
);
CREATE INDEX IF NOT EXISTS session_commits_session ON session_commits(session_id);
CREATE TABLE IF NOT EXISTS redactions(
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    placeholder TEXT NOT NULL,
    original TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(session_id, placeholder)
);
"""


def utc_now():
    """Current UTC time as an ISO 8601 string with seconds, e.g. '2026-12-05T18:04:11+00:00'."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id():
    """A new random record ID (32 hex characters)."""
    return uuid.uuid4().hex


def init_schema(conn):
    """Creates a fresh database at SCHEMA_VERSION, or upgrades an older one step by step."""
    existing = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sessions'").fetchone()
    if existing:
        version = schema_version(conn) or 1
        if version > SCHEMA_VERSION:
            raise SchemaTooNew(f"database schema {version} is newer than this app ({SCHEMA_VERSION})")
        for target in range(version + 1, SCHEMA_VERSION + 1):
            _run_migration(conn, target)
    conn.executescript(SCHEMA)
    with conn:
        conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)",
                     (str(SCHEMA_VERSION),))


def _run_migration(conn, target):
    """Runs one upgrade step in a transaction with foreign keys off, as SQLite's table rebuild requires."""
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            MIGRATIONS[target](conn)
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"migration to schema {target} left {len(broken)} broken references")
            conn.execute("INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                         "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(target),))
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _rebuild(conn, table, create_sql, columns):
    """Replaces a table with a new definition, keeping its rows (SQLite's documented rebuild steps)."""
    cols = ", ".join(columns)
    conn.execute(create_sql.replace(f"CREATE TABLE IF NOT EXISTS {table}(", f"CREATE TABLE {table}_new("))
    conn.execute(f"INSERT INTO {table}_new({cols}) SELECT {cols} FROM {table}")
    conn.execute(f"DROP TABLE {table}")
    conn.execute(f"ALTER TABLE {table}_new RENAME TO {table}")


def _table_sql(name):
    start = SCHEMA.index(f"CREATE TABLE IF NOT EXISTS {name}(")
    return SCHEMA[start:SCHEMA.index(");", start) + 2]


def _migrate_2(conn):
    """0.1.0 -> remote-assisted chat, contexts and milestone goals."""
    for col in ("route TEXT NOT NULL DEFAULT 'local'", "provider TEXT", "provider_conversation TEXT",
                "provider_state TEXT NOT NULL DEFAULT 'none'", "context_ids TEXT NOT NULL DEFAULT '[]'",
                "consent_json TEXT NOT NULL DEFAULT '{}'"):
        conn.execute(f"ALTER TABLE sessions ADD COLUMN {col}")
    for col in ("route TEXT NOT NULL DEFAULT 'local'", "outbound_text TEXT", "remote_state TEXT NOT NULL DEFAULT ''"):
        conn.execute(f"ALTER TABLE turns ADD COLUMN {col}")
    _rebuild(conn, "goals", _table_sql("goals"),
             ["id", "text", "target", "target_date", "status", "pinned", "created_utc", "updated_utc"])
    _rebuild(conn, "progress", _table_sql("progress"),
             ["id", "goal_id", "kind", "note", "entry_date", "origin", "proposal_id", "created_utc"])
    for name in ("contexts", "goal_contexts", "milestones", "applied_proposals", "chat_proposals", "redactions"):
        conn.execute(_table_sql(name))
    goals = [r[0] for r in conn.execute("SELECT id FROM goals")]
    if goals:
        # Every goal now belongs to at least one context; earlier goals share one the user can rename.
        cid, now = new_id(), utc_now()
        conn.execute("INSERT INTO contexts(id, name, body, version, created_utc, updated_utc) "
                     "VALUES(?, 'My goals', '', 1, ?, ?)", (cid, now, now))
        conn.executemany("INSERT INTO goal_contexts(goal_id, context_id) VALUES(?, ?)", [(g, cid) for g in goals])


def _migrate_3(conn):
    """Sessions can be continued after a finished review. committed_seq is the last turn a finished review
    covered, so the next review drafts only from what came after it."""
    conn.execute("ALTER TABLE sessions ADD COLUMN committed_seq INTEGER NOT NULL DEFAULT 0")
    conn.execute("UPDATE sessions SET committed_seq = (SELECT COALESCE(MAX(seq), 0) FROM turns "
                 "WHERE turns.session_id = sessions.id) WHERE state = 'reviewed'")


def _migrate_4(conn):
    """End session is a commit with no per-item review: what each commit changed, so it can be undone."""
    conn.execute(_table_sql("session_commits"))


def _migrate_5(conn):
    """Session modes: formal (every earlier session) or yapping, with the yapping style."""
    conn.execute("ALTER TABLE sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'formal' "
                 "CHECK(mode IN ('formal', 'yapping'))")
    conn.execute("ALTER TABLE sessions ADD COLUMN yap_style TEXT NOT NULL DEFAULT 'explore'")


MIGRATIONS = {2: _migrate_2, 3: _migrate_3, 4: _migrate_4, 5: _migrate_5}


def connect(path=":memory:"):
    """Opens (and if needed creates) a reflection database. ':memory:' gives a private
    in-memory database for session-only chats and tests. Rows come back as sqlite3.Row."""
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        _copy_before_upgrade(conn, path)
    init_schema(conn)
    return conn


def _copy_before_upgrade(conn, path):
    """Before an older database is upgraded, keeps a consistent copy next to it (reflection.db.v1.bak)."""
    version = schema_version(conn)
    if version is None or version >= SCHEMA_VERSION:
        return
    copy_path = f"{path}.v{version}.bak"
    if not os.path.exists(copy_path):
        dest = sqlite3.connect(copy_path)
        try:
            conn.backup(dest)
        finally:
            dest.close()


def schema_version(conn):
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.OperationalError:
        return None
    return int(row[0]) if row else None
