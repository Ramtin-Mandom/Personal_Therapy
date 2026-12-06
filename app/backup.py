"""User-initiated consistent backups and verified restore.

Backups use the SQLite online backup API, so they are consistent while the app runs. A restore is
first copied into a temporary private file beside the live database and verified (integrity,
schema version, foreign keys and evidence references) before it can replace anything.
"""
import os
import shutil
import sqlite3

from app import db


def backup_to(conn, dest_path):
    """Writes a consistent copy of `conn` to dest_path (overwriting it)."""
    if os.path.exists(dest_path):
        os.remove(dest_path)
    dest = sqlite3.connect(dest_path)
    try:
        conn.backup(dest)
        dest.execute("PRAGMA journal_mode = DELETE")
    finally:
        dest.close()


def verify(path):
    """Returns a list of problems with a database file; an empty list means it can be restored."""
    problems = []
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as e:
        return [f"cannot open: {e}"]
    try:
        conn.row_factory = sqlite3.Row
        try:
            ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError as e:
            return [f"not a reflection database: {e}"]
        if ok != "ok":
            problems.append(f"integrity check failed: {ok}")
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        needed = {"meta", "sessions", "turns", "review_drafts", "goals", "progress", "memories", "evidence"}
        if not needed <= tables:
            problems.append("missing tables: " + ", ".join(sorted(needed - tables)))
            return problems
        version = db.schema_version(conn)
        if version is None or not 1 <= version <= db.SCHEMA_VERSION:
            problems.append(f"schema version {version} is not supported")   # older ones are upgraded on open
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            problems.append(f"{len(fk)} broken references")
        record_tables = [t for t in ("memories", "progress", "goals", "milestones", "contexts") if t in tables]
        orphan = conn.execute(
            "SELECT COUNT(*) FROM evidence WHERE " +
            " AND ".join(f"record_id NOT IN (SELECT id FROM {t})" for t in record_tables)).fetchone()[0]
        if orphan:
            problems.append(f"{orphan} evidence links point to missing records")
    finally:
        conn.close()
    return problems


def stage_restore(src_path, live_path):
    """Copies a backup next to the live database and verifies the copy.
    Returns (staged_path, problems). The caller confirms with the user, then calls `replace`."""
    staged = live_path + ".restore"
    shutil.copyfile(src_path, staged)
    problems = verify(staged)
    if problems:
        os.remove(staged)
    return staged, problems


def replace(staged_path, live_path):
    """Swaps the verified copy in. The live connection must already be closed."""
    for suffix in ("-wal", "-shm"):
        if os.path.exists(live_path + suffix):
            os.remove(live_path + suffix)
    os.replace(staged_path, live_path)
