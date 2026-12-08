import json

from app import db

PERSISTENCE = ("saved", "session_only")
MODES = ("formal", "yapping")
STATES = ("draft", "open", "ended", "reviewed")
ROLES = ("user", "assistant", "journal")
DELIVERIES = ("pending", "answered", "unanswered", "stopped", "reply", "journal")

def create_session(conn, title, persistence, mode="formal") -> str:
    if persistence not in PERSISTENCE:
        raise ValueError(f"Persistence must be one of {PERSISTENCE}")
    if mode not in MODES:
        raise ValueError(f"Mode must be one of {MODES}")
    
    session_id = db.new_id()
    now = db.utc_now()
    with conn:
        conn.execute(
            """
            INSERT INTO sessions (id, title, persistence, state, revision, 
            created_utc, updated_utc, draft_text, mode)
            VALUES (?, ?, ?, 'draft', 0, ?, ?, '', ?)
            """,
            (session_id, title, persistence, now, now, mode)
        )
    return session_id

def get_session(conn, session_id) -> dict | None:
    row = conn.execute(
        "SELECT * FROM sessions WHERE id = ?", 
        (session_id,)
    ).fetchone()
    return dict(row) if row else None

def list_sessions(conn) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM sessions ORDER BY updated_utc DESC, created_utc DESC"
    ).fetchall()
    return [dict(row) for row in rows]

def titles(conn) -> list[str]:
    rows = conn.execute("SELECT title FROM sessions").fetchall()
    return [row["title"] for row in rows]

def rename_session(conn, session_id, title):
    stripped = title.strip()
    if not stripped:
        raise ValueError("Title cannot be blank")
    with conn:
        conn.execute(
            "UPDATE sessions SET title = ? WHERE id = ?",
            (stripped, session_id)
        )

def set_draft(conn, session_id, text):
    with conn:
        conn.execute(
            "UPDATE sessions SET draft_text = ? WHERE id = ?",
            (text, session_id)
        )

def update_settings(conn, session_id, feeling, depth, approach):
    with conn:
        conn.execute(
            "UPDATE sessions SET feeling = ?, depth = ?, approach = ? WHERE id = ?",
            (feeling, depth, approach, session_id)
        )

def set_yap_style(conn, session_id, style):
    with conn:
        conn.execute("UPDATE sessions SET yap_style = ? WHERE id = ?", (style, session_id))

def set_state(conn, session_id, state):
    if state not in STATES:
        raise ValueError(f"State must be one of {STATES}")
    with conn:
        conn.execute(
            "UPDATE sessions SET state = ? WHERE id = ?",
            (state, session_id)
        )

def bump_revision(conn, session_id) -> int:
    with conn:
        cursor = conn.execute(
            "UPDATE sessions SET revision = revision + 1 WHERE id = ? RETURNING revision",
            (session_id,)
        )
        row = cursor.fetchone()
        return row["revision"] if row else 0

def add_turn(conn, session_id, role, text, settings_json, delivery, route="local", outbound_text=None,
             turn_id=None) -> str:
    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}")
    if delivery not in DELIVERIES:
        raise ValueError(f"Delivery must be one of {DELIVERIES}")
    
    turn_id = turn_id or db.new_id()
    now = db.utc_now()
    
    with conn:
        # Get max seq
        res = conn.execute(
            "SELECT MAX(seq) FROM turns WHERE session_id = ?",
            (session_id,)
        ).fetchone()
        max_seq = res[0] if res[0] is not None else 0
        new_seq = max_seq + 1
        
        # Insert turn
        conn.execute(
            """
            INSERT INTO turns (id, session_id, seq, role, text, created_utc, 
            settings_json, delivery, route, outbound_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (turn_id, session_id, new_seq, role, text, now, settings_json, delivery, route, outbound_text)
        )
        
        # Update session
        conn.execute(
            """
            UPDATE sessions 
            SET updated_utc = ?, 
                state = CASE WHEN state = 'draft' THEN 'open' ELSE state END
            WHERE id = ?
            """,
            (now, session_id)
        )
        
    return turn_id

def set_turn_delivery(conn, turn_id, delivery):
    if delivery not in DELIVERIES:
        raise ValueError(f"Delivery must be one of {DELIVERIES}")
    with conn:
        conn.execute(
            "UPDATE turns SET delivery = ? WHERE id = ?",
            (delivery, turn_id)
        )

def set_turn_remote(conn, turn_id, remote_state):
    """'' (not sent), 'sent' (answered) or 'unknown' (the provider may have received it)."""
    if remote_state not in ("", "sent", "unknown"):
        raise ValueError(remote_state)
    with conn:
        conn.execute("UPDATE turns SET remote_state = ? WHERE id = ?", (remote_state, turn_id))


def set_route(conn, session_id, route):
    if route not in ("local", "remote"):
        raise ValueError(route)
    with conn:
        conn.execute("UPDATE sessions SET route = ? WHERE id = ?", (route, session_id))


def set_context_ids(conn, session_id, context_ids):
    with conn:
        conn.execute("UPDATE sessions SET context_ids = ? WHERE id = ?", (json.dumps(list(context_ids)), session_id))


def set_provider(conn, session_id, provider, conversation, state):
    """state: none (nothing sent), creating (first send not confirmed), active, blocked (cannot continue)."""
    if state not in ("none", "creating", "active", "blocked"):
        raise ValueError(state)
    with conn:
        conn.execute("UPDATE sessions SET provider = ?, provider_conversation = ?, provider_state = ? WHERE id = ?",
                     (provider, conversation, state, session_id))


def set_consent(conn, session_id, consent):
    with conn:
        conn.execute("UPDATE sessions SET consent_json = ? WHERE id = ?", (json.dumps(consent), session_id))


def list_turns(conn, session_id) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM turns WHERE session_id = ? ORDER BY seq",
        (session_id,)
    ).fetchall()
    return [dict(row) for row in rows]

def discard_if_empty(conn, session_id) -> bool:
    row = conn.execute(
        "SELECT draft_text FROM sessions WHERE id = ?",
        (session_id,)
    ).fetchone()
    
    if not row:
        return False
    
    turn_count = conn.execute(
        "SELECT COUNT(*) FROM turns WHERE session_id = ?",
        (session_id,)
    ).fetchone()[0]
    
    if turn_count == 0 and not row["draft_text"].strip():
        with conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        return True
    
    return False
