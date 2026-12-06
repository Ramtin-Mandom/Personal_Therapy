

def collect(conn):
    """Read records from the reflection database into plain Python data for an export."""
    # Sessions ordered by created_utc DESC
    sessions_query = """
        SELECT id, title, persistence, state, feeling, depth, approach, summary, created_utc, updated_utc
        FROM sessions
        ORDER BY created_utc DESC
    """
    sessions_rows = conn.execute(sessions_query).fetchall()

    # Turns for each session ordered by seq
    turns_query = """
        SELECT id, role, text, created_utc
        FROM turns
        WHERE session_id = ?
        ORDER BY seq
    """

    sessions = []
    for row in sessions_rows:
        session_dict = dict(row)
        # Fetch turns for this session
        turns_rows = conn.execute(turns_query, (row["id"],)).fetchall()
        turns = [dict(tr) for tr in turns_rows]
        session_dict["turns"] = turns
        sessions.append(session_dict)

    # Goals ordered by created_utc ASC
    goals_query = """
        SELECT id, text, outcome, target, target_date, status, pinned, completed_utc, created_utc, updated_utc
        FROM goals
        ORDER BY created_utc ASC
    """
    goals_rows = conn.execute(goals_query).fetchall()

    # Progress for each goal ordered by entry_date DESC then created_utc DESC
    progress_query = """
        SELECT id, kind, note, entry_date, origin, created_utc
        FROM progress
        WHERE goal_id = ?
        ORDER BY entry_date DESC, created_utc DESC
    """

    goals = []
    for row in goals_rows:
        goal_dict = dict(row)
        # Fetch progress for this goal
        progress_rows = conn.execute(progress_query, (row["id"],)).fetchall()
        progress = [dict(pr) for pr in progress_rows]
        goal_dict["progress"] = progress
        goal_dict["milestones"] = [dict(m) for m in conn.execute(
            "SELECT id, title, criteria, status, met_utc FROM milestones WHERE goal_id = ? ORDER BY position, "
            "created_utc", (row["id"],))]
        goal_dict["context_ids"] = [r[0] for r in conn.execute(
            "SELECT context_id FROM goal_contexts WHERE goal_id = ? ORDER BY context_id", (row["id"],))]
        goals.append(goal_dict)

    # Memories: only active (active = 1), ordered by confirmed_utc DESC
    memories_query = """
        SELECT id, kind, text, origin, goal_id, confirmed_utc, version
        FROM memories
        WHERE active = 1
        ORDER BY confirmed_utc DESC
    """
    memories_rows = conn.execute(memories_query).fetchall()

    # Evidence for each memory ordered by rowid
    evidence_query = """
        SELECT session_id, turn_id, speaker, note
        FROM evidence
        WHERE record_id = ?
        ORDER BY rowid
    """

    memories = []
    for row in memories_rows:
        memory_dict = dict(row)
        # Fetch evidence for this memory
        evidence_rows = conn.execute(evidence_query, (row["id"],)).fetchall()
        evidence = [dict(er) for er in evidence_rows]
        memory_dict["evidence"] = evidence
        memories.append(memory_dict)

    contexts = [dict(r) for r in conn.execute(
        "SELECT id, name, body, version, created_utc, updated_utc FROM contexts ORDER BY name COLLATE NOCASE")]
    return {"sessions": sessions, "contexts": contexts, "goals": goals, "memories": memories}
