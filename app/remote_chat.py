"""Controller part: remote-assisted turns.

A remote turn has two background steps. First the local model routes the message (`app/router.py`): does it
ask for something to be passed to Dot, or for a change to goals? The app builds the request from the message,
the selected contexts, the goals that fit and any history the provider does not have yet, as the user wrote
them, plus an APP REQUEST section for what the router found. If the destination or the set of sources is new
for this session, the user reviews it in the preview and may remove or edit parts. Only then is the user's
turn saved and the request sent through the provider adapter.

The provider answers in the router's format: the answer, the message for Dot and proposals. `router.split`
takes it apart and `_dispatch` sends each part where it belongs.

One provider conversation belongs to one Reflection session. Its provider is fixed once anything has
been sent. If the conversation cannot be continued, the session is marked blocked; a replacement is
never created silently. A send whose outcome is unknown (stopped, timed out) is retried with the same
request and turn reference, which the provider is told to answer only once.
"""
import json
import os
import uuid
from dataclasses import dataclass

from app import db, goals_repo, providers, remote_request, router, safety, yapping
from app import proposals as proposals_mod
from app import sessions_repo as srepo
from app.context import select_recent_turns
from app.domain import SessionSettings
from app.ollama_client import ModelError
from app.reply_text import ReplyError, sanitize_reply

REMOTE_HISTORY_TOKENS = 2500
REMOTE_REPLY_CHARS = 2400
REMOTE_YAPPING_CHARS = 12000      # yapping answers are unshaped and can go into detail (app/yapping.py)
REMOTE_TIMEOUT = 300
YAPPING_EFFORT = "high"          # yapping turns think harder than the provider's default (medium)


@dataclass
class PreparedSend:
    session_key: object        # the Current object the user was on; the send is dropped if it changed
    text: str
    turn_id: str
    provider_id: str
    request: remote_request.OutboundRequest
    needs_review: bool
    app: dict = None                              # {"route": router.Route.to_json()}: what the answer must contain
    origin: str = "pc"                            # pc or phone: where the request is reviewed (app/phone_api.py)


class RemoteChatMixin:
    # ------------------------------------------------------------------ providers
    def check_providers(self):
        """Checks every provider client in the background; results arrive as a providers_checked event."""
        def work(token):
            return {s.id: self._adapter(s.id).check() for s in providers.SPECS}

        def done(result):
            self.provider_status = result
            self.listener(self._event("providers_checked"))

        def failed(exc):
            self.provider_status = {s.id: providers.Availability(False, str(exc)) for s in providers.SPECS}
            self.listener(self._event("providers_checked"))

        self.jobs.submit(work, done, failed)

    def _adapter(self, provider_id):
        return self.adapter_factory(provider_id)

    def remote_provider_id(self):
        return self.pref("remote_provider") or ""

    def set_remote_provider(self, provider_id):
        if provider_id and providers.spec(provider_id) is None:
            raise ValueError("unknown provider")
        self.set_pref("remote_provider", provider_id)

    def session_provider_id(self, session_id=None):
        """The provider a session uses: fixed once something was sent, else the one chosen in Settings."""
        s = self.session(session_id)
        if s and s.get("provider") and s.get("provider_state") != "none":
            return s["provider"]
        return self.remote_provider_id()

    def remote_block_reason(self):
        """Why remote-assisted chat cannot be used for the current session, or "" when it can."""
        pid = self.session_provider_id()
        spec = providers.spec(pid)
        if spec is None:
            return "Choose a remote provider in Settings → Providers first."
        av = self.provider_status.get(pid)
        if av is not None and not av.ok:
            return f"{spec.label} is unavailable: {av.reason}"
        if self.current.persistence == "session_only" and not spec.session_only_ok:
            return spec.session_only_note
        s = self.session()
        if s and s.get("provider_state") == "blocked":
            return ("This session's remote conversation can't be continued. Start a new session for remote-assisted "
                    "chat; local chat still works here.")
        return ""

    def set_route(self, route):
        if route not in ("local", "remote"):
            raise ValueError(route)
        if route == "remote":
            reason = self.remote_block_reason()
            if reason:
                raise ValueError(reason)
        self.current.route = route
        if self.current.id:
            srepo.set_route(self.conn_for(self.current.id), self.current.id, route)

    def destination(self, provider_id=None):
        spec = providers.spec(provider_id or self.session_provider_id())
        return {"provider": spec.id, "model": spec.model, "effort": spec.effort} if spec else {}

    # ------------------------------------------------------------------ step 1: route and build the request
    def prepare_remote(self, text, origin="pc"):
        """Starts a remote-assisted turn. Emits remote_review (the user must approve the preview), or sends
        straight away when this destination and these sources were approved before; remote_failed when the
        request could not be prepared. The composer text is not touched here. `origin` "phone": the request is
        reviewed on the phone, and each event says so in data["origin"]."""
        text = text.strip()
        if not text:
            raise ValueError("empty message")
        yap = self.current.mode == "yapping"
        if self.current.settings.feeling is None and not yap:
            raise ValueError("choose a feeling before the first reply")
        if self.pending is not None or self.preparing is not None:
            raise RuntimeError("a reply is already being prepared")
        reason = self.remote_block_reason()
        if reason:
            raise ValueError(reason)
        cur = self.current
        provider_id = self.session_provider_id()
        sid = cur.id
        contexts = self.selected_contexts()
        if not yap:      # a yapping turn is never routed and sends no goals
            inputs = self._route_inputs(sid)
            relevant = remote_request.relevant_goals(self.goal_details(self.goals_in_view()), text)
            every_goal = self.goal_details(goals_repo.list_goals(self.store))
        history = self._history_for_provider(sid) if sid else []
        turn_id = db.new_id()
        flags = {f for f, hit in (("danger", safety.danger_cue(text)), ("medical", safety.medical_request(text))) if hit}

        def work(token):
            if yap:
                return router.Route()
            return self._route(text, inputs, token)      # the local model decides what the message needs

        def done(r):
            self.preparing = None
            if self.current is not cur:
                return                                      # the user moved to another session
            ctx = [{"id": c["id"], "name": c["name"], "body": c["body"], "version": c["version"]} for c in contexts]
            if yap:
                request = remote_request.build_yapping(cur.settings, flags, f"T-{turn_id[:12]}", text, ctx, history)
                app = {"route": r.to_json(), "mode": "yapping"}
            else:
                # A change to goals needs every goal the user could mean; otherwise the few that fit the message.
                goals = every_goal if r.goals else relevant
                request = remote_request.build(cur.settings, flags, f"T-{turn_id[:12]}", text, ctx, goals, history)
                request = request.with_app(router.task_text(r))
                app = {"route": r.to_json()}
            consent = json.loads(self.session()["consent_json"]) if self.session() else {}
            review = remote_request.needs_review(consent, self.destination(provider_id), request.sources())
            self.prepared = PreparedSend(cur, text, turn_id, provider_id, request, review, app, origin)
            if review:
                self.listener(self._event("remote_review", cur.id, {"origin": origin}))
            else:
                result = self._commit_remote(self.prepared, request)
                self.listener(self._event("remote_sent", self.current.id, {**result, "origin": origin}))

        def failed(exc):
            self.preparing = None
            message = str(exc) if isinstance(exc, ModelError) else "The request could not be prepared."
            self.listener(self._event("remote_failed", cur.id, {"message": message, "origin": origin}))

        def cancelled():
            self.preparing = None
            self.listener(self._event("remote_failed", cur.id, {"message": "Stopped. Nothing was sent.",
                                                                "origin": origin}))

        self.preparing = self.jobs.submit(work, done, failed, cancelled)

    def _history_for_provider(self, sid):
        """Turns the provider has not seen yet: everything after the last remote turn it answered."""
        turns = [t for t in srepo.list_turns(self.conn_for(sid), sid)
                 if t["role"] != "assistant" or t["delivery"] == "reply"]
        last = max((i for i, t in enumerate(turns) if t["route"] == "remote" and t["remote_state"] == "sent"),
                   default=-1)
        unseen = [t for t in turns[last + 1:] if t["route"] != "remote" or t["role"] != "user"
                  or t["remote_state"] == ""]
        if last >= 0:   # replies to remote turns were produced by the provider itself
            unseen = [t for t in unseen if not (t["role"] == "assistant" and t["route"] == "remote")]
        selected, _ = select_recent_turns(unseen, REMOTE_HISTORY_TOKENS)
        return selected

    # ------------------------------------------------------------------ step 2: the user's decision
    def prepared_request(self):
        return self.prepared.request if self.prepared else None

    def approve_remote(self, request=None):
        """Sends the prepared turn with the (possibly edited or reduced) request the user approved."""
        p = self.prepared
        if p is None or p.session_key is not self.current:
            raise ValueError("nothing is waiting to be sent")
        request = request or p.request
        result = self._commit_remote(p, request, approved=True)
        return result

    def decline_remote(self):
        """Nothing is sent and nothing new is stored; the draft stays in the composer."""
        self.prepared = None

    def _commit_remote(self, p, request, approved=False):
        self.prepared = None
        sid = self._ensure_row()
        conn = self.conn_for(sid)
        if approved:
            s = srepo.get_session(conn, sid)
            old = json.loads(s["consent_json"] or "{}")
            dest = self.destination(p.provider_id)
            sources = request.sources() | (set(old.get("sources", [])) if old.get("destination") == dest else set())
            srepo.set_consent(conn, sid, remote_request.consent_record(dest, sources))
        outbound = json.dumps({"provider": p.provider_id, "request": request.render(), "labels": request.labels,
                               "app": p.app})
        tid = srepo.add_turn(conn, sid, "user", p.text, self.current.settings.to_json(), "pending", route="remote",
                             outbound_text=outbound, turn_id=p.turn_id)
        srepo.set_draft(conn, sid, "")
        self._send_remote(sid, tid)
        return {"turn_id": tid, "danger": safety.danger_cue(p.text)}

    # ------------------------------------------------------------------ step 3: send over one conversation
    def _workdir(self, sid):
        path = os.path.join(self.data_dir, "remote", sid)
        os.makedirs(path, exist_ok=True)
        return path

    def _send_remote(self, sid, tid):
        conn = self.conn_for(sid)
        s = srepo.get_session(conn, sid)
        turn = conn.execute("SELECT * FROM turns WHERE id = ?", (tid,)).fetchone()
        outbound = json.loads(turn["outbound_text"])
        provider_id = outbound["provider"]
        yap = (outbound.get("app") or {}).get("mode") == "yapping"
        # Built at send time from the turn's own settings, so earlier sessions and retries get the current prompt.
        header = remote_request.header_for("yapping" if yap else "reflection",
                                           SessionSettings.from_json(turn["settings_json"]))
        state, conversation = s["provider_state"], s["provider_conversation"]
        if state == "blocked":
            raise ValueError("This session's remote conversation can't be continued.")
        if state != "none" and s["provider"] != provider_id:
            raise ValueError("This session already uses another provider.")
        spec = providers.spec(provider_id)
        first = state == "none"
        if first:
            conversation = str(uuid.uuid4()) if spec.client == "claude" else None
            srepo.set_provider(conn, sid, provider_id, conversation, "creating")
            state = "creating"
        adapter = self._adapter(provider_id)
        cwd = self._workdir(sid)
        srepo.set_turn_remote(conn, tid, "unknown")       # from here on the provider may receive it

        def remember(cid):
            if srepo.get_session(self.conn_for(sid), sid):
                srepo.set_provider(self.conn_for(sid), sid, provider_id, cid, "creating")

        def call(create, cid):
            # Every remote turn may search the web; a yapping turn is plain conversation with no answer format.
            return adapter.send(conversation_id=cid, create=create, prompt=outbound["request"],
                                system=header, schema=None if yap else remote_request.REPLY_SCHEMA, cwd=cwd,
                                token=token_box[0], timeout=REMOTE_TIMEOUT,
                                on_conversation=lambda c: self.jobs.post(remember, c), web_search=True,
                                effort=YAPPING_EFFORT if yap else None)

        token_box = [None]

        def work(token):
            token_box[0] = token
            if state == "active":
                return call(False, conversation)
            if first or conversation is None:              # nothing can exist yet
                try:
                    return call(True, conversation)
                except providers.ProviderError as e:
                    if e.code != "exists" or conversation is None:
                        raise
                    return call(False, conversation)
            try:                                           # creating: the first send was never confirmed
                return call(False, conversation)
            except providers.ProviderError as e:
                if e.code != "continuation":
                    raise
                return call(True, conversation)            # it was never created: create it, same ID

        def done(result):
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is None:
                return
            srepo.set_provider(c, sid, provider_id, result.conversation_id, "active")
            r = router.Route.from_json((outbound.get("app") or {}).get("route"))
            try:
                # A yapping answer keeps only its text: no suggestions, and no Dot part (it was never routed).
                out = router.split(result.data, r, outbound["labels"], suggestions=not yap)
                out.answer = sanitize_reply(yapping.tidy_answer(out.answer) if yap else out.answer,
                                            REMOTE_YAPPING_CHARS if yap else REMOTE_REPLY_CHARS)
            except (proposals_mod.ProposalError, ReplyError):
                srepo.set_turn_delivery(c, tid, "unanswered")
                self.listener(self._event("reply_failed", sid, {"turn_id": tid, "code": "malformed"}))
                return
            if safety.unsafe_medical_reply(out.answer):
                out.answer, out.proposals = safety.MEDICAL_FALLBACK, []
            reply_id = srepo.add_turn(c, sid, "assistant", out.answer, turn["settings_json"], "reply", route="remote")
            srepo.set_turn_delivery(c, tid, "answered")
            srepo.set_turn_remote(c, tid, "sent")
            cards = self._dispatch(sid, reply_id, out)
            self.listener(self._event("reply", sid, {"turn_id": tid, "proposals": cards}))

        def failed(exc):
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is None:
                return
            code = exc.code if isinstance(exc, providers.ProviderError) else "failed"
            srepo.set_turn_delivery(c, tid, "unanswered")
            if code == "unavailable":
                srepo.set_turn_remote(c, tid, "")          # the client never started: nothing was sent
            if code == "continuation":
                srepo.set_provider(c, sid, provider_id, srepo.get_session(c, sid)["provider_conversation"], "blocked")
                self.current.route = "local" if self.current.id == sid else self.current.route
                srepo.set_route(c, sid, "local")
                self.listener(self._event("remote_blocked", sid))
            self.listener(self._event("reply_failed", sid, {"turn_id": tid, "code": code, "message": str(exc)}))

        def cancelled():
            self.pending = None
            c = self.conn_for(sid)
            if srepo.get_session(c, sid) is not None:
                srepo.set_turn_delivery(c, tid, "stopped")
            self.listener(self._event("reply_stopped", sid, {"turn_id": tid}))

        token = self.jobs.submit(work, done, failed, cancelled)
        self.pending = (sid, tid, token)

    # ------------------------------------------------------------------ what was sent
    def outbound_for(self, turn_id, session_id=None):
        """The exact request sent (or prepared) for a remote turn, for the preview."""
        sid = session_id or self.current.id
        row = self.conn_for(sid).execute("SELECT outbound_text FROM turns WHERE id = ?", (turn_id,)).fetchone()
        return json.loads(row["outbound_text"]) if row and row["outbound_text"] else None

    def last_outbound(self):
        sid = self.current.id
        if not sid:
            return None
        row = self.conn_for(sid).execute(
            "SELECT id FROM turns WHERE session_id = ? AND route = 'remote' AND role = 'user' ORDER BY seq DESC LIMIT 1",
            (sid,)).fetchone()
        return self.outbound_for(row["id"]) if row else None

    def remote_state(self):
        s = self.session()
        return {"provider": s["provider"], "state": s["provider_state"], "conversation": s["provider_conversation"]} \
            if s else {"provider": None, "state": "none", "conversation": None}
