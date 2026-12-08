"""Application controller: the only owner of the reflection databases.

The UI sends typed intents (plain method calls) and renders plain text it gets back. Slow work
(routing, model replies, remote sends, draft summaries) runs on the single background worker; its
results come back through `Jobs.drain` on the UI thread and are announced with `Event`s to the listener.
Contexts, goals and milestones are in `app/planning.py`; remote-assisted turns in `app/remote_chat.py`;
routing a message and dispatching the parts of its answer in `app/routing_flow.py` (with `app/router.py`).
"""
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime

from app import approaches, backup, db, deletion, export_data, export_format, goals_repo, memory_repo, prompts, safety
from app import contexts_repo, dictation, providers, router, secret_store, session_commit, slack_dot, yapping
from app import proposals as proposals_mod
from app import sessions_repo as srepo
from app.context import select_recent_turns
from app.domain import Depth, Feeling, SessionSettings
from app.dictation_flow import DictationMixin
from app.dot_flow import DotMixin, open_url
from app.jobs import Jobs
from app.planning import PlanningMixin
from app.remote_chat import RemoteChatMixin
from app.routing_flow import RoutingMixin
from app.ollama_client import DEFAULT_URL, Cancelled, ModelError, OllamaClient
from app.reply_text import ReplyError, looks_like_tool_request, sanitize_reply
from app.timefmt import session_title

DEFAULT_MODEL = "qwen3.5:9b"
CONTEXT_BUDGET_TOKENS = 2500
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
    route: str = "local"                          # local or remote (remote-assisted)
    context_ids: list = field(default_factory=list)   # reusable contexts selected for this session
    mode: str = "formal"                          # formal (reflection) or yapping (app/yapping.py)


class Controller(PlanningMixin, RemoteChatMixin, RoutingMixin, DotMixin, DictationMixin):
    def __init__(self, data_dir, listener=None, client=None, adapters=None, slack=None, secrets=None,
                 url_opener=None, audio=None, transcriber=None):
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
        self.preparing = None         # cancel token while a remote turn is being routed
        self.prepared = None          # a remote turn waiting for the user's approval
        self.pending_commits = {}     # session-only chats: sid -> (revision, Draft) waiting to be saved
        # Send to Dot (app/dot_flow.py): Slack client factory, Credential Manager, link opener, the send in progress
        self.slack_factory = slack or slack_dot.SlackClient
        self.secrets = secrets or secret_store.default_store()
        self.url_opener = url_opener or open_url
        self.dot_sending = set()      # dot_message card IDs being posted to Slack
        # Dictation (app/dictation_flow.py): microphone layer, transcriber, the dictation in progress
        self._audio_backend, self._audio_factory = None, audio or dictation.SoundDeviceBackend
        self.transcriber_factory = transcriber or dictation.Transcriber
        self._speech = None
        self.speech_install = None
        self.dictation = None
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
        mode = s.get("mode") or "formal"
        settings = SessionSettings(Feeling(s["feeling"]) if s["feeling"] else None, Depth(s["depth"]),
                                   approaches.resolve(s["approach"]).id,
                                   yapping.resolve(s.get("yap_style")).id if mode == "yapping" else None)
        self.current = Current(s["persistence"], settings, s["id"], mode=mode)
        ids = json.loads(s.get("context_ids") or "[]")
        self.current.context_ids = [c["id"] for c in contexts_repo.get_many(self.store, ids)]
        self.current.route = "remote" if s.get("route") == "remote" and s.get("provider_state") != "blocked" else "local"
        return s

    def audio(self):
        """The microphone layer, created on first use (importing PortAudio costs startup time)."""
        if self._audio_backend is None:
            self._audio_backend = self._audio_factory()
        return self._audio_backend

    def _leave_current(self):
        self.cancel_dictation()                       # a transcript never lands in another session
        self.prepared = None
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

    def set_mode(self, mode):
        """Formal or yapping. Like storage, the mode can be chosen only before the session has a row."""
        if self.current.id is not None:
            raise ValueError("the mode is fixed once a session has content")
        if mode not in yapping.MODES:
            raise ValueError(f"unknown session mode: {mode!r}")
        self.current.mode = mode
        style = yapping.DEFAULT_STYLE if mode == "yapping" else None
        self.current.settings = self.current.settings.replace(style=style)

    def _ensure_row(self):
        if self.current.id is None:
            conn = self._conn_for_persistence(self.current.persistence)
            title = session_title(datetime.now(), self._all_titles())
            sid = srepo.create_session(conn, title, self.current.persistence, self.current.mode)
            s = self.current.settings
            srepo.update_settings(conn, sid, s.feeling.value if s.feeling else None, s.depth.value, s.approach)
            if s.style:
                srepo.set_yap_style(conn, sid, s.style)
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

    def set_settings(self, feeling=None, depth=None, approach=None, style=None):
        """Changes the current session's controls. They apply from the next message sent; a reply already
        being prepared keeps the settings captured with its turn. `approach` is an ID from app.approaches;
        `style` an ID from app.yapping, for yapping sessions only."""
        if approach is not None and not approaches.is_known(approach):
            raise ValueError(f"unknown reflection approach: {approach!r}")
        if style is not None:
            if self.current.mode != "yapping":
                raise ValueError("only yapping sessions have a style")
            if not yapping.is_known(style):
                raise ValueError(f"unknown yapping style: {style!r}")
        changes = {k: v for k, v in (("feeling", feeling), ("depth", depth), ("approach", approach),
                                     ("style", style)) if v}
        self.current.settings = self.current.settings.replace(**changes)
        if self.current.id:
            s = self.current.settings
            conn = self.conn_for(self.current.id)
            srepo.update_settings(conn, self.current.id, s.feeling.value if s.feeling else None, s.depth.value,
                                  s.approach)
            if s.style:
                srepo.set_yap_style(conn, self.current.id, s.style)

    def rename(self, session_id, title):
        srepo.rename_session(self.conn_for(session_id), session_id, title)

    # ------------------------------------------------------------------ context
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
        if self.current.settings.feeling is None and self.current.mode != "yapping":
            raise ValueError("choose a feeling before the first reply")
        if self.pending is not None or self.preparing is not None:
            raise RuntimeError("a reply is already being prepared")
        sid = self._ensure_row()
        conn = self.conn_for(sid)
        tid = srepo.add_turn(conn, sid, "user", text, self.current.settings.to_json(), "pending")
        srepo.set_draft(conn, sid, "")
        danger = safety.danger_cue(text)
        self._request_reply(sid, tid)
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

    def _request_reply(self, sid, tid):
        """The router decides first, in the same job, whether the message needs more than an answer (a message
        for Dot, a change to goals). If it does, the local model answers in the router's format and the parts
        are dispatched when it arrives (`_dispatch`); otherwise it answers in plain text."""
        conn = self.conn_for(sid)
        all_turns = srepo.list_turns(conn, sid)
        idx = next(i for i, t in enumerate(all_turns) if t["id"] == tid)
        history = [t for t in all_turns[:idx + 1] if t["role"] != "assistant" or t["delivery"] == "reply"]
        selected, omitted = select_recent_turns(history, CONTEXT_BUDGET_TOKENS)
        user_text = all_turns[idx]["text"]
        settings = SessionSettings.from_json(all_turns[idx]["settings_json"])
        flags = set()
        if safety.danger_cue(user_text):
            flags.add("danger")
        if safety.medical_request(user_text):
            flags.add("medical")
        if (srepo.get_session(conn, sid) or {}).get("mode") == "yapping":
            return self._request_yapping_reply(sid, tid, all_turns[idx]["settings_json"], selected, omitted,
                                               settings, flags)
        # Context is the selected contexts and the goals in view (those linked to them, or the pinned goal).
        contexts = self.selected_contexts()
        goals = self.goal_details(self.goals_in_view(), notes=0)
        messages = prompts.chat_messages(settings, selected, flags=flags, omitted=omitted, contexts=contexts,
                                         goals=goals)
        limits = prompts.reply_limits(settings)
        model = self.pref("model")
        inputs = self._route_inputs(sid, exclude_turn=tid)

        def clean(text):
            try:
                text = sanitize_reply(text, limits.max_chars)
            except ReplyError as e:
                if "danger" in flags:
                    return safety.SAFETY_FALLBACK
                raise ModelError("malformed", "the model returned no text") from e
            return safety.MEDICAL_FALLBACK if safety.unsafe_medical_reply(text) else text

        def work(token):
            r = self._route(user_text, inputs, token)
            if not r.any():
                text, _ = self.client.chat(model, messages, limits.num_predict, token)
                if looks_like_tool_request(text):
                    raise ModelError("malformed", "the model asked to run a tool")
                return router.Output(clean(text), "", [], [])
            task = router.task_text(r, with_guide=True)
            if r.goals:
                task += "\n\nLABELS FOR CHANGES (the user's goals, milestones and contexts)\n" + inputs["catalog"].text()
            msgs = messages + [{"role": "system", "content": task + "\n\n" + router.FORMAT}]
            raw, _ = self.client.chat(model, msgs, limits.num_predict + 500, token, json_schema=router.OUTPUT_SCHEMA)
            try:
                out = router.split(router.parse_json(raw), r, inputs["catalog"].labels)
            except proposals_mod.ProposalError:
                # The local model broke the format: answer in plain text instead. The user's quoted request still
                # goes to Dot, and a change to goals becomes a notice (`router.split` fills both in).
                text, _ = self.client.chat(model, messages, limits.num_predict, token)
                if looks_like_tool_request(text):
                    raise ModelError("malformed", "the model asked to run a tool")
                out = router.split({"answer": clean(text), "dot": "", "proposals": []}, r, inputs["catalog"].labels)
            out.answer = clean(out.answer)
            if out.answer == safety.MEDICAL_FALLBACK:
                out.proposals = []
            return out

        def done(out):
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is None:
                return
            reply_id = srepo.add_turn(c, sid, "assistant", out.answer, all_turns[idx]["settings_json"], "reply")
            srepo.set_turn_delivery(c, tid, "answered")
            cards = self._dispatch(sid, reply_id, out)
            self.listener(Event("reply", sid, {"turn_id": tid, "proposals": cards}))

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

    def _request_yapping_reply(self, sid, tid, settings_json, selected, omitted, settings, flags):
        """A yapping reply: one plain answer from the local model, never routed (no Dot, no goal changes).
        The selected contexts are optional background; goals aren't sent."""
        messages = yapping.chat_messages(settings, selected, flags=flags, omitted=omitted,
                                         contexts=self.selected_contexts())
        limits = yapping.reply_limits(settings)
        model = self.pref("model")

        def work(token):
            text, _ = self.client.chat(model, messages, limits.num_predict, token)
            if looks_like_tool_request(text):
                raise ModelError("malformed", "the model asked to run a tool")
            try:
                text = sanitize_reply(text, limits.max_chars)
            except ReplyError as e:
                if "danger" in flags:
                    return safety.SAFETY_FALLBACK
                raise ModelError("malformed", "the model returned no text") from e
            return safety.MEDICAL_FALLBACK if safety.unsafe_medical_reply(text) else text

        def done(text):
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is None:
                return
            srepo.add_turn(c, sid, "assistant", text, settings_json, "reply")
            srepo.set_turn_delivery(c, tid, "answered")
            self.listener(Event("reply", sid, {"turn_id": tid, "proposals": 0}))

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

    # ------------------------------------------------------------------ end session: a commit
    def end_session(self, final_journal_text=""):
        """Pauses the transcript and has the local model write the commit for what came after the last one: a
        detailed summary and the resolution for each context and goal. A saved session is committed as soon
        as that is ready; a session-only one waits for save_pending_commit (its contexts live on disk)."""
        if self.pending is not None or self.preparing is not None:
            raise RuntimeError("settle the current reply first")
        if final_journal_text.strip():
            self.write_journal(final_journal_text)
        sid = self.current.id
        if sid is None:
            raise ValueError("nothing to end")
        conn = self.conn_for(sid)
        srepo.set_draft(conn, sid, "")
        if srepo.get_session(conn, sid).get("mode") == "yapping":
            # Closing a yapping session writes nothing: no summary, no commit, no model call.
            srepo.set_state(conn, sid, "reviewed")
            return srepo.bump_revision(conn, sid)
        srepo.set_state(conn, sid, "ended")
        revision = srepo.bump_revision(conn, sid)
        self.start_draft(sid, revision)
        return revision

    def start_draft(self, sid, revision):
        """Drafts the commit in the background. Emits review_ready ({"committed": bool}) or review_failed."""
        conn = self.conn_for(sid)
        since = srepo.get_session(conn, sid)["committed_seq"]       # turns an earlier commit already covered
        turns = [t for t in srepo.list_turns(conn, sid)
                 if t["seq"] > since and (t["role"] != "assistant" or t["delivery"] == "reply")]
        if not turns:
            self._draft_ready(sid, revision, session_commit.Draft())
            return
        contexts = contexts_repo.list_contexts(self.store)
        goals = self.goal_details(goals_repo.list_goals(self.store), notes=0)
        for g in goals:
            g["context_ids"] = goals_repo.goal_context_ids(self.store, g["goal"]["id"])
        messages, labels = session_commit.commit_messages(turns, contexts, goals)
        size = session_commit.request_size(messages)
        model = self.pref("model")
        user_texts = [t["text"] for t in turns if t["role"] in ("user", "journal")]

        def work(token):
            text, _ = self.client.chat(model, messages, size["num_predict"], token, temperature=0.2,
                                       num_ctx=size["num_ctx"], json_schema=session_commit.COMMIT_SCHEMA,
                                       read_timeout=600)
            draft = session_commit.parse_commit(text, labels)
            return session_commit.add_reported_milestones(draft, user_texts, goals)

        def failed(exc):
            self.review_job = None
            code = exc.code if isinstance(exc, ModelError) else (
                "malformed" if isinstance(exc, session_commit.CommitParseError) else "failed")
            self.listener(Event("review_failed", sid, {"revision": revision, "code": code}))

        def cancelled():
            self.review_job = None
            self.listener(Event("review_failed", sid, {"revision": revision, "code": "stopped"}))

        def done(draft):
            self.review_job = None
            self._draft_ready(sid, revision, draft)

        self.review_job = self.jobs.submit(work, done, failed, cancelled)

    def _draft_ready(self, sid, revision, draft):
        s = self.session(sid)
        if s is None or s["state"] != "ended" or s["revision"] != revision:
            return                                          # returned to the chat or deleted meanwhile
        if s["persistence"] == "session_only":
            self.pending_commits[sid] = (revision, draft)
            self.listener(Event("review_ready", sid, {"revision": revision, "committed": False}))
            return
        try:
            self._commit(sid, revision, draft)
        except Exception as e:  # noqa: BLE001 - shown on the summary page; the session stays ended
            self.listener(Event("review_failed", sid, {"revision": revision, "code": "failed", "message": str(e)}))
            return
        self.listener(Event("review_ready", sid, {"revision": revision, "committed": True}))

    def _commit(self, sid, revision, draft):
        self.pending_commits.pop(sid, None)
        return session_commit.apply(self.store, self.conn_for(sid), sid, revision, draft, date.today().isoformat())

    def pending_commit(self, sid=None):
        """For a session-only chat: the draft waiting for Save to this device, or None."""
        entry = self.pending_commits.get(sid or self.current.id)
        return entry[1] if entry else None

    def save_pending_commit(self, sid):
        revision, draft = self.pending_commits[sid]
        return self._commit(sid, revision, draft)

    def write_summary_myself(self, sid, summary):
        """Commits the user's own summary, with no changes to contexts or goals."""
        return self._commit(sid, self.session(sid)["revision"], session_commit.Draft(summary=summary.strip()))

    def close_without_summary(self, sid):
        """Ends the session with no summary and no changes to contexts or goals."""
        return self._commit(sid, self.session(sid)["revision"], session_commit.Draft())

    def last_commit(self, sid=None):
        sid = sid or self.current.id
        return session_commit.latest(self.conn_for(sid), sid) if sid else None

    def undo_commit(self, sid):
        """Reverses the latest commit's changes to contexts and goals (see session_commit.undo)."""
        return session_commit.undo(self.store, self.conn_for(sid), sid)

    def return_to_chat(self, sid):
        """Leaves an ended session that hasn't been committed yet; a new revision starts."""
        conn = self.conn_for(sid)
        if srepo.get_session(conn, sid)["state"] != "ended":
            raise ValueError("only an ended session can return to the chat")
        if self.review_job:
            self.review_job.cancel()
        self.pending_commits.pop(sid, None)
        srepo.set_state(conn, sid, "open")
        srepo.bump_revision(conn, sid)

    def continue_session(self, sid):
        """Opens a committed session for more conversation. What the commit saved stays saved, the remote
        provider conversation is kept (the next remote send resumes it), and the next End session covers only
        the turns that come after this point."""
        conn = self.conn_for(sid)
        s = srepo.get_session(conn, sid)
        if s is None or s["state"] != "reviewed":
            raise ValueError("only a finished session can be continued")
        srepo.set_state(conn, sid, "open")
        srepo.bump_revision(conn, sid)

    # ------------------------------------------------------------------ memory from earlier versions
    # Approved memory came from the item-by-item review of 0.1 and early 0.2. It is no longer used as context
    # or created, but stays viewable, deletable and exportable.
    def memories(self):
        return memory_repo.list_memories(self.store)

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
        self.cancel_dictation()
        tokens = [t for t in (self.pending[2] if self.pending else None, self.review_job, self.preparing) if t]
        self.jobs.shutdown(tokens)
        self._leave_current()
        self.store.close()
        self.mem.close()
