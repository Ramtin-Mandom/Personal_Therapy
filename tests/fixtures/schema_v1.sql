-- Reflection schema version 1 (app 0.1.0), kept to test migrations.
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
