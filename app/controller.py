"""Application controller: the only owner of the reflection databases.

The UI sends typed intents (plain method calls) and renders plain text it gets back. Slow work
(model replies, redaction, remote sends, draft summaries) runs on the single background worker; its
results come back through `Jobs.drain` on the UI thread and are announced with `Event`s to the listener.
Contexts, goals and milestones are in `app/planning.py`; remote-assisted turns in `app/remote_chat.py`;
requests in the chat to change goals and contexts in `app/actions_flow.py` (with `app/intent.py`).
"""
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime

from app import approaches, backup, db, deletion, export_data, export_format, goals_repo, memory_repo, prompts, safety
from app import contexts_repo, providers
from app import proposals as proposals_mod
from app import sessions_repo as srepo
from app.context import rank_memories, select_recent_turns, topic_words
from app.domain import Depth, Feeling, SessionSettings
from app.actions_flow import ActionsMixin
from app.jobs import Jobs
from app.planning import PlanningMixin
from app.remote_chat import RemoteChatMixin
from app.ollama_client import DEFAULT_URL, Cancelled, ModelError, OllamaClient
from app.reply_text import ReplyError, looks_like_tool_request, sanitize_reply
from app.review_parse import Proposal, ReviewParseError, parse_review
from app.timefmt import session_title

DEFAULT_MODEL = "qwen3.5:9b"
CONTEXT_BUDGET_TOKENS = 2500
MEMORY_LIMIT = 5
PREF_DEFAULTS = {"theme": "light", "text_scale": "100", "storage_default": "saved", "model": DEFAULT_MODEL,
                 "sessions_hidden": "0", "progress_hidden": "0", "default_approach": approaches.DEFAULT_ID}


@dataclass
class Event:
    kind: str           # reply, reply_failed, reply_stopped, model_status, review_ready, review_failed,
    #                     remote_review, remote_sent, remote_failed, remote_blocked, providers_checked
    session_id: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class Current:
    """The session on screen. id is None until the first nonblank draft or turn."""
    persistence: str
    settings: SessionSettings
    id: str | None = None
    excluded: set = field(default_factory=set)   # memory items the user removed for the next turn
    route: str = "local"                          # local or remote (remote-assisted)
    context_ids: list = field(default_factory=list)   # reusable contexts selected for this session


class Controller(PlanningMixin, RemoteChatMixin, ActionsMixin):
    def __init__(self, data_dir, listener=None, client=None, adapters=None):
        os.makedirs(data_dir, exist_ok=True)
        self.data_dir = data_dir
        self.db_path = os.path.join(data_dir, "reflection.db")
        self.store = db.connect(self.db_path)
        self.mem = db.connect(":memory:")
        self.jobs = Jobs()
        self.listener = listener or (lambda event: None)
        self.client = client or OllamaClient(DEFAULT_URL)
        self.model_status = "checking"
        self.available_models = []
        self.pending = None   # (session_id, user_turn_id, token) for the reply in flight
        self.review_job = None
        self.adapter_factory = adapters or providers.adapter_for
        self.provider_status = {}     # provider ID -> Availability, filled by check_providers()
        self.preparing = None         # cancel token while a private copy is being made
        self.prepared = None          # a remote turn waiting for the user's approval
        self.redaction_cache = {}     # (provider, segment key, original text) -> redacted text, this session only
        self.current = self._blank_current()

    def _event(self, kind, session_id=None, data=None):
        return Event(kind, session_id or "", data or {})

    # ------------------------------------------------------------------ preferences
    def pref(self, key):
        row = self.store.execute("SELECT value FROM prefs WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else PREF_DEFAULTS.get(key, "")

    def set_pref(self, key, value):
        with self.store:
            self.store.execute("INSERT INTO prefs(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE "
                               "SET value = excluded.value", (key, str(value)))

    def default_approach(self):
        """The approach new sessions start with (Settings -> Sessions). Unknown saved IDs fall back."""
        return approaches.resolve(self.pref("default_approach")).id

    def set_default_approach(self, approach_id):
        """Changes the default for new sessions. A session that has not been written yet is still new, so it
        follows the change; a started session keeps its own approach."""
        if not approaches.is_known(approach_id):
            raise ValueError(f"unknown reflection approach: {approach_id!r}")
        self.set_pref("default_approach", approach_id)
        if self.current.id is None:
            self.current.settings = self.current.settings.replace(approach=approach_id)

    def _blank_current(self, persistence=None):
        return Current(persistence or self.pref("storage_default"), SessionSettings(approach=self.default_approach()))

    # ------------------------------------------------------------------ helpers
    def conn_for(self, session_id):
        """The database holding a session: the in-memory one for session-only chats."""
        if session_id and self.mem.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone():
            return self.mem
        return self.store

    def _conn_for_persistence(self, persistence):
        return self.mem if persistence == "session_only" else self.store

    def session(self, session_id=None):
        sid = session_id or self.current.id
        if not sid:
            return None
        return srepo.get_session(self.conn_for(sid), sid)

    def turns(self, session_id=None):
        sid = session_id or self.current.id
        return srepo.list_turns(self.conn_for(sid), sid) if sid else []

    def list_sessions(self):
        rows = srepo.list_sessions(self.mem) + srepo.list_sessions(self.store)
        rows.sort(key=lambda s: (s["updated_utc"], s["created_utc"]), reverse=True)
        return rows

    def _all_titles(self):
        return srepo.titles(self.store) + srepo.titles(self.mem)

    # ------------------------------------------------------------------ model availability
    def check_model(self):
        def work(token):
            return self.client.list_models()

        def done(models):
            self.available_models = models
            self.model_status = "ready" if self.pref("model") in models else "model_missing"
            self.listener(Event("model_status"))

        def failed(exc):
            self.available_models = []
            self.model_status = "unavailable"
            self.listener(Event("model_status"))

        self.jobs.submit(work, done, failed)

    # ------------------------------------------------------------------ sessions
    def new_session(self, persistence=None):
        self._leave_current()
        self.current = self._blank_current(persistence)
        return self.current

    def open_session(self, session_id):
        self._leave_current()
        s = srepo.get_session(self.conn_for(session_id), session_id)
        if s is None:
            raise KeyError(session_id)
        settings = SessionSettings(Feeling(s["feeling"]) if s["feeling"] else None, Depth(s["depth"]),
                                   approaches.resolve(s["approach"]).id)
        self.current = Current(s["persistence"], settings, s["id"])
        ids = json.loads(s.get("context_ids") or "[]")
        self.current.context_ids = [c["id"] for c in contexts_repo.get_many(self.store, ids)]
        self.current.route = "remote" if s.get("route") == "remote" and s.get("provider_state") != "blocked" else "local"
        return s

    def _leave_current(self):
        self.prepared = None
        self.redaction_cache.clear()
        sid = self.current.id
        if sid and (self.pending is None or self.pending[0] != sid):
            if srepo.discard_if_empty(self.conn_for(sid), sid):
                self.current.id = None

    def set_persistence(self, persistence):
        """Storage can be chosen only before the session has a row."""
        if self.current.id is not None:
            raise ValueError("storage is fixed once a session has content")
        if persistence not in ("saved", "session_only"):
            raise ValueError(persistence)
        self.current.persistence = persistence

    def _ensure_row(self):
        if self.current.id is None:
            conn = self._conn_for_persistence(self.current.persistence)
            title = session_title(datetime.now(), self._all_titles())
            sid = srepo.create_session(conn, title, self.current.persistence)
            s = self.current.settings
            srepo.update_settings(conn, sid, s.feeling.value if s.feeling else None, s.depth.value, s.approach)
            srepo.set_route(conn, sid, self.current.route)
            srepo.set_context_ids(conn, sid, self.current.context_ids)
            self.current.id = sid
        return self.current.id

    def set_draft(self, text):
        """Autosaves the composer. The first nonblank draft creates a resumable Draft row; clearing the
        text before the first turn removes it again. Returns True if the history list changed."""
        sid = self.current.id
        if sid is None:
            if not text.strip():
                return False
            sid = self._ensure_row()
            srepo.set_draft(self.conn_for(sid), sid, text)
            return True
        conn = self.conn_for(sid)
        srepo.set_draft(conn, sid, text)
        s = srepo.get_session(conn, sid)
        if s and s["state"] == "draft" and not text.strip():
            if srepo.discard_if_empty(conn, sid):
                self.current.id = None
                return True
        return False

    def set_settings(self, feeling=None, depth=None, approach=None):
        """Changes the current session's controls. They apply from the next message sent; a reply already
        being prepared keeps the settings captured with its turn. `approach` is an ID from app.approaches."""
        if approach is not None and not approaches.is_known(approach):
            raise ValueError(f"unknown reflection approach: {approach!r}")
        changes = {k: v for k, v in (("feeling", feeling), ("depth", depth), ("approach", approach)) if v}
        self.current.settings = self.current.settings.replace(**changes)
        if self.current.id:
            s = self.current.settings
            srepo.update_settings(self.conn_for(self.current.id), self.current.id,
                                  s.feeling.value if s.feeling else None, s.depth.value, s.approach)

    def rename(self, session_id, title):
        srepo.rename_session(self.conn_for(session_id), session_id, title)

    # ------------------------------------------------------------------ context
    def context_items(self, draft_text=""):
        """The pinned goal and ranked approved memories proposed for the next turn, minus removals."""
        items = []
        goal = goals_repo.get_pinned_goal(self.store)
        if goal and goal["status"] == "active":
            items.append({"key": "goal:" + goal["id"], "type": "goal", "label": "Active goal",
                          "text": goal["text"], "record": goal})
        mems = [m for m in memory_repo.list_memories(self.store) if m["kind"] != "next_step"]
        step = memory_repo.latest_next_step(self.store)
        if step:
            items.append({"key": "mem:" + step["id"], "type": "memory", "label": "Agreed next step",
                          "text": step["text"], "record": step})
        words = topic_words(draft_text + " " + " ".join(t["text"] for t in self.turns()[-4:]))
        for m in rank_memories(mems, goal["id"] if goal else None, words, MEMORY_LIMIT):
            items.append({"key": "mem:" + m["id"], "type": "memory",
                          "label": prompts.KIND_LABELS.get(m["kind"], m["kind"]).capitalize(),
                          "text": m["text"], "record": m})
        return [i for i in items if i["key"] not in self.current.excluded]

    def exclude_context(self, key):
        self.current.excluded.add(key)

    def restore_context(self):
        self.current.excluded.clear()

    # ------------------------------------------------------------------ turns and replies
    def write_journal(self, text):
        """Saves an entry with no model reply (always available, also offline)."""
        text = text.strip()
        if not text:
            return None
        sid = self._ensure_row()
        conn = self.conn_for(sid)
        tid = srepo.add_turn(conn, sid, "journal", text, self.current.settings.to_json(), "journal")
        srepo.set_draft(conn, sid, "")
        return tid

    def send(self, text):
        """Saves the user's turn, then asks the local model for a reply in the background.
        Returns {"turn_id", "danger"}; danger tells the UI to surface the help card."""
        text = text.strip()
        if not text:
            raise ValueError("empty message")
        if self.current.settings.feeling is None:
            raise ValueError("choose a feeling before the first reply")
        if self.pending is not None or self.preparing is not None:
            raise RuntimeError("a reply is already being prepared")
        sid = self._ensure_row()
        conn = self.conn_for(sid)
        tid = srepo.add_turn(conn, sid, "user", text, self.current.settings.to_json(), "pending")
        srepo.set_draft(conn, sid, "")
        danger = safety.danger_cue(text)
        self._request_reply(sid, tid, self._request_inputs(text, sid, exclude_turn=tid))
        self.current.excluded.clear()
        return {"turn_id": tid, "danger": danger}

    def retry(self, turn_id):
        """Asks again for the same turn. A remote turn is resent with the exact request approved before,
        in the same provider conversation and with the same turn reference."""
        sid = self.current.id
        if self.pending is not None or self.preparing is not None:
            raise RuntimeError("a reply is already being prepared")
        conn = self.conn_for(sid)
        row = conn.execute("SELECT route FROM turns WHERE id = ?", (turn_id,)).fetchone()
        srepo.set_turn_delivery(conn, turn_id, "pending")
        if row["route"] == "remote":
            try:
                self._send_remote(sid, turn_id)
            except ValueError:
                srepo.set_turn_delivery(conn, turn_id, "unanswered")
                raise
        else:
            self._request_reply(sid, turn_id)

    def edit_failed(self, turn_id):
        """Takes an unanswered message back into the composer. Returns its text."""
        conn = self.conn_for(self.current.id)
        row = conn.execute("SELECT text, delivery, route, remote_state FROM turns WHERE id = ?", (turn_id,)).fetchone()
        if row is None or row["delivery"] not in ("unanswered", "stopped"):
            raise ValueError("only an unanswered message can be edited")
        if row["route"] == "remote" and row["remote_state"] == "unknown":
            raise ValueError("This message may already have reached the provider. Retry it, so it is answered once.")
        with conn:
            conn.execute("DELETE FROM turns WHERE id = ?", (turn_id,))
        return row["text"]

    def stop(self):
        if self.pending:
            self.pending[2].cancel()
        if self.preparing:
            self.preparing.cancel()

    def _request_reply(self, sid, tid, requests=None):
        """`requests`: pipeline inputs when the message may ask to change goals or contexts (only for a newly
        sent message, never a retry, so cards are made once). The pipeline runs first, in the same job, and
        its cards are stored before the reply arrives."""
        conn = self.conn_for(sid)
        all_turns = srepo.list_turns(conn, sid)
        idx = next(i for i, t in enumerate(all_turns) if t["id"] == tid)
        history = [t for t in all_turns[:idx + 1] if t["role"] != "assistant" or t["delivery"] == "reply"]
        selected, omitted = select_recent_turns(history, CONTEXT_BUDGET_TOKENS)
        user_text = all_turns[idx]["text"]
        settings = SessionSettings.from_json(all_turns[idx]["settings_json"])
        ctx = self.context_items(user_text)
        goal = next((i["record"] for i in ctx if i["type"] == "goal"), None)
        step = next((i["text"] for i in ctx if i["label"] == "Agreed next step"), None)
        mems = [i["record"] for i in ctx if i["type"] == "memory" and i["label"] != "Agreed next step"]
        flags = set()
        if safety.danger_cue(user_text):
            flags.add("danger")
        if safety.medical_request(user_text):
            flags.add("medical")
        contexts = self.selected_contexts()
        goals = self.goal_details(self.goals_in_view(), notes=0) if contexts else ()
        messages = prompts.chat_messages(settings, selected, mems, goal, step, flags, omitted, contexts, goals)
        limits = prompts.reply_limits(settings)
        model = self.pref("model")

        def work(token):
            msgs = messages
            if requests:
                try:
                    plan = self._run_pipeline(user_text, requests, token)
                except Cancelled:
                    raise
                except Exception:          # a broken request step must never cost the user their reply
                    plan = None
                if plan is not None:
                    self.jobs.post(self._store_cards, sid, tid, plan.cards)
                    note = plan.reply_note()
                    if note:
                        msgs = [messages[0], {"role": "system", "content": note}] + messages[1:]
            text, _ = self.client.chat(model, msgs, limits.num_predict, token)
            if looks_like_tool_request(text):
                raise ModelError("malformed", "the model asked to run a tool")
            try:
                clean = sanitize_reply(text, limits.max_chars)
            except ReplyError as e:
                if "danger" in flags:
                    return safety.SAFETY_FALLBACK
                raise ModelError("malformed", "the model returned no text") from e
            if safety.unsafe_medical_reply(clean):
                return safety.MEDICAL_FALLBACK
            return clean

        def done(reply):
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is None:
                return
            srepo.add_turn(c, sid, "assistant", reply, all_turns[idx]["settings_json"], "reply")
            srepo.set_turn_delivery(c, tid, "answered")
            self.listener(Event("reply", sid, {"turn_id": tid}))

        def failed(exc):
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is not None:
                srepo.set_turn_delivery(c, tid, "unanswered")
            code = exc.code if isinstance(exc, ModelError) else "failed"
            if code in ("unavailable", "model_missing"):
                self.model_status = code
                self.listener(Event("model_status"))
            self.listener(Event("reply_failed", sid, {"turn_id": tid, "code": code}))

        def cancelled():
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is not None:
                srepo.set_turn_delivery(c, tid, "stopped")
            self.listener(Event("reply_stopped", sid, {"turn_id": tid}))

        token = self.jobs.submit(work, done, failed, cancelled)
        self.pending = (sid, tid, token)

    # ------------------------------------------------------------------ end and review
    def end_session(self, final_journal_text=""):
        """Freezes the transcript and starts a local draft summary of what came after the last finished
        review. Finishing that review commits it; the session can then be continued (continue_session)."""
        if self.pending is not None or self.preparing is not None:
            raise RuntimeError("settle the current reply first")
        if final_journal_text.strip():
            self.write_journal(final_journal_text)
        sid = self.current.id
        if sid is None:
            raise ValueError("nothing to end")
        conn = self.conn_for(sid)
        srepo.set_draft(conn, sid, "")
        srepo.set_state(conn, sid, "ended")
        revision = srepo.bump_revision(conn, sid)
        self.start_draft(sid, revision)
        return revision

    def start_draft(self, sid, revision):
        conn = self.conn_for(sid)
        since = srepo.get_session(conn, sid)["committed_seq"]       # turns an earlier review already covered
        turns = [t for t in srepo.list_turns(conn, sid)
                 if t["seq"] > since and (t["role"] != "assistant" or t["delivery"] == "reply")]
        if not turns:
            memory_repo.save_review_draft(conn, sid, revision, "", self._carry_chat_proposals(sid, []))
            self.listener(Event("review_ready", sid, {"revision": revision}))
            return
        goal = goals_repo.get_pinned_goal(self.store)
        contexts = self.selected_contexts() if self.current.id == sid else []
        ctx_labels = {f"C{i}": {"id": c["id"], "version": c["version"]} for i, c in enumerate(contexts, start=1)}
        messages, labels = prompts.review_messages(turns[-60:], goal, contexts)
        user_labels = {lab for lab, real in labels.items()
                       if next(t for t in turns if t["id"] == real)["role"] in ("user", "journal")}
        model = self.pref("model")

        def work(token):
            text, _ = self.client.chat(model, messages, 900, token, temperature=0.2, num_ctx=8192,
                                       json_schema=prompts.REVIEW_SCHEMA, read_timeout=300)
            summary, props = parse_review(text, set(labels), user_labels, ctx_labels)
            mapped = [p.replace(source_turn_ids=tuple(labels[s] for s in p.source_turn_ids)) for p in props]
            return summary, mapped

        def done(result):
            self.review_job = None
            summary, props = result
            goal_now = goals_repo.get_pinned_goal(self.store)
            props = [p.replace(goal_id=goal_now["id"]) if p.kind in ("progress", "setback") and goal_now else p
                     for p in props]
            memory_repo.save_review_draft(self.conn_for(sid), sid, revision, summary,
                                          self._carry_chat_proposals(sid, props))
            self.listener(Event("review_ready", sid, {"revision": revision}))

        def failed(exc):
            self.review_job = None
            code = exc.code if isinstance(exc, ModelError) else (
                "malformed" if isinstance(exc, ReviewParseError) else "failed")
            self.listener(Event("review_failed", sid, {"revision": revision, "code": code}))

        def cancelled():
            self.review_job = None
            self.listener(Event("review_failed", sid, {"revision": revision, "code": "stopped"}))

        self.review_job = self.jobs.submit(work, done, failed, cancelled)

    def write_summary_myself(self, sid, revision):
        memory_repo.save_review_draft(self.conn_for(sid), sid, revision, "", self._carry_chat_proposals(sid, []))

    def _carry_chat_proposals(self, sid, props):
        """Suggestions from the chat that are still open join the review, where context updates are decided."""
        conn = self.conn_for(sid)
        carried = []
        for row in proposals_mod.list_chat_proposals(conn, sid, ("pending", "in_review")):
            if row["kind"] in proposals_mod.CARD_KINDS:      # a notice or an unanswered choice isn't a change
                proposals_mod.update_chat_proposal(conn, row["id"], status="dismissed")
                continue
            text = self.describe_proposal(row)["detail"] if row["kind"] != "goal_new" else row["payload"]["title"]
            carried.append(Proposal(id=row["id"], kind=row["kind"], text=text[:300] or row["kind"],
                                    source_turn_ids=(row["turn_id"],) if row["turn_id"] else (),
                                    origin="model_inference", data=json.dumps(row["payload"])))
            proposals_mod.update_chat_proposal(conn, row["id"], status="in_review")
        return list(props) + carried

    def rebase_proposal(self, sid, proposal_id):
        """After the user has seen the current version of a context, lets an update apply to it."""
        draft = self.review_draft(sid)
        props = []
        for p in draft["proposals"]:
            if p.id == proposal_id and p.kind == "context_update":
                payload = p.payload
                ctx = self.context(payload["context_id"])
                if ctx is None:
                    raise ValueError("this context was deleted")
                if payload["change"] == "replace" and ctx["body"].count(payload["replaces"]) != 1:
                    payload = {**payload, "change": "append"}       # the passage is gone: offer it as an addition
                p = p.replace(data=json.dumps({**payload, "base_version": ctx["version"]}))
            props.append(p)
        self.save_review(sid, draft["summary"], props)
        return props

    def review_draft(self, sid=None):
        sid = sid or self.current.id
        s = self.session(sid)
        if s is None:
            return None
        return memory_repo.get_review_draft(self.conn_for(sid), sid, s["revision"])

    def save_review(self, sid, summary, proposals):
        s = self.session(sid)
        memory_repo.save_review_draft(self.conn_for(sid), sid, s["revision"], summary, proposals)

    def finish_review(self, sid, summary, proposals):
        s = self.session(sid)
        conn = self.conn_for(sid)
        memory_repo.save_review_draft(conn, sid, s["revision"], summary, proposals)
        result = memory_repo.commit_review(self.store, conn, sid, s["revision"], summary, proposals,
                                           date.today().isoformat())
        self._settle_chat_proposals(sid, {p.id: p.decision for p in proposals})
        return result

    def _settle_chat_proposals(self, sid, decisions):
        conn = self.conn_for(sid)
        for row in proposals_mod.list_chat_proposals(conn, sid, ("pending", "in_review")):
            status = "accepted" if decisions.get(row["id"]) == "approved" else "dismissed"
            proposals_mod.update_chat_proposal(conn, row["id"], status=status)

    def close_without_review(self, sid):
        """Closes the session with no summary and no memory."""
        s = self.session(sid)
        conn = self.conn_for(sid)
        memory_repo.save_review_draft(conn, sid, s["revision"], "", [])
        result = memory_repo.commit_review(self.store, conn, sid, s["revision"], "", [], date.today().isoformat())
        self._settle_chat_proposals(sid, {})
        return result

    def return_to_chat(self, sid):
        """Reopens an ended session; the old draft is superseded and a new revision starts."""
        conn = self.conn_for(sid)
        if srepo.get_session(conn, sid)["state"] != "ended":
            raise ValueError("only an ended session can return to the chat")
        if self.review_job:
            self.review_job.cancel()
        memory_repo.supersede_drafts(conn, sid)
        for row in proposals_mod.list_chat_proposals(conn, sid, ("in_review",)):
            proposals_mod.update_chat_proposal(conn, row["id"], status="pending")
        srepo.set_state(conn, sid, "open")
        srepo.bump_revision(conn, sid)

    def continue_session(self, sid):
        """Opens a reviewed session for more conversation. What the earlier review saved stays saved, the
        remote provider conversation is kept (the next remote send resumes it), and the next End session
        reviews only the turns that come after this point."""
        conn = self.conn_for(sid)
        s = srepo.get_session(conn, sid)
        if s is None or s["state"] != "reviewed":
            raise ValueError("only a finished session can be continued")
        srepo.set_state(conn, sid, "open")
        srepo.bump_revision(conn, sid)

    # ------------------------------------------------------------------ approved memory
    def memories(self):
        return memory_repo.list_memories(self.store)

    def next_step(self):
        return memory_repo.latest_next_step(self.store)

    def set_next_step(self, text):
        return memory_repo.add_memory(self.store, "next_step", text, "user_entry")

    def edit_memory(self, memory_id, text):
        memory_repo.update_memory_text(self.store, memory_id, text)

    def delete_memory(self, memory_id):
        memory_repo.delete_memory(self.store, memory_id)

    # ------------------------------------------------------------------ privacy and storage
    def deletion_preview(self, session_id):
        return deletion.preview(self.store, self.conn_for(session_id), session_id)

    def delete_session(self, session_id, keep_derived=False):
        if self.pending and self.pending[0] == session_id:
            self.pending[2].cancel()
        deletion.delete_session(self.store, self.conn_for(session_id), session_id, keep_derived)
        if self.current.id == session_id:
            self.current = self._blank_current()

    def export(self, path, fmt):
        data = export_data.collect(self.store)
        stamp = db.utc_now()
        text = export_format.to_json(data, stamp) if fmt == "json" else export_format.to_markdown(data, stamp)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def backup(self, path):
        backup.backup_to(self.store, path)

    def stage_restore(self, path):
        return backup.stage_restore(path, self.db_path)

    def apply_restore(self, staged):
        if self.pending:
            self.pending[2].cancel()
        self.store.close()
        backup.replace(staged, self.db_path)
        self.store = db.connect(self.db_path)
        self.current = self._blank_current()

    def has_unsaved_session_only(self):
        return bool(srepo.list_sessions(self.mem))

    def shutdown(self):
        tokens = [t for t in (self.pending[2] if self.pending else None, self.review_job, self.preparing) if t]
        self.jobs.shutdown(tokens)
        self._leave_current()
        self.store.close()
        self.mem.close()
