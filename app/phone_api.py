"""Phone access: what a logged-in phone may do with the reflection data, as controller intents.

Every method runs on the UI thread (the HTTP server hands requests over through `phone_server.Bridge`), so the
controller stays the only owner of the database and its state. The phone sees saved sessions only:
session-only chats stay on the PC. It can read a session's transcript, talk in it, change its feeling, depth and
contexts and reflection approach, stop a reply, End session (the same commit to contexts and goals as on the
PC), undo that commit's changes and continue a finished session. It can read contexts and active goals, tick
milestones, and change two settings: the default approach for new sessions and the local model.

The phone and the PC window are one user's two views of the same chat: when the phone talks in a session,
the PC switches to it. A session's route (local or remote-assisted) works as on the PC: for a remote turn the PC
builds the request and, when it needs review (`remote_request.needs_review`), hands the exact request to the
phone, which approves it (optionally without some blocks) or declines it. Then the PC sends it to the provider
and stores the answer as usual. Nothing reaches the provider without that approval or an earlier one for the
same destination and sources.

Errors: ValueError is a bad request, KeyError an unknown session, RuntimeError a conflict (something is
already in progress).
"""
import json

from app import approaches, goals_repo, providers, safety, session_commit, yapping
from app import sessions_repo as srepo
from app.domain import Depth, Feeling

MAX_MESSAGE = 8000


class PhoneApi:
    def __init__(self, ctl, before_switch=None, settings_changed=None):
        self.ctl = ctl
        self.before_switch = before_switch or (lambda: None)   # the PC window saves its composer draft
        self.settings_changed = settings_changed or (lambda: None)   # the PC window redraws Settings
        self.review_failed = {}                                 # session ID -> code of the failed summary
        self.remote_error = {}                                  # session ID -> why a phone remote send failed

    def on_event(self, event):
        """Called with every controller event (on the UI thread)."""
        if event.kind == "remote_failed" and event.data.get("origin") == "phone":
            self.remote_error[event.session_id] = event.data.get("message", "The request wasn't sent.")
        elif event.kind in ("remote_review", "remote_sent"):
            self.remote_error.pop(event.session_id, None)
        if event.kind == "review_failed":
            self.review_failed[event.session_id] = event.data.get("code", "failed")
        elif event.kind == "review_ready":
            self.review_failed.pop(event.session_id, None)

    # ------------------------------------------------------------------ reading
    def list_sessions(self):
        return [{"id": s["id"], "title": s["title"], "state": s["state"], "updated_utc": s["updated_utc"],
                 "summary": s["summary"] or "", "mode": s.get("mode") or "formal"}
                for s in srepo.list_sessions(self.ctl.store) if s["state"] != "draft"]

    def _saved(self, sid):
        s = srepo.get_session(self.ctl.store, sid) if isinstance(sid, str) else None
        if s is None or s["persistence"] != "saved":
            raise KeyError(sid)
        return s

    def _busy(self, sid):
        ctl = self.ctl
        return bool((ctl.pending and ctl.pending[0] == sid)
                    or (ctl.preparing is not None and ctl.current.id == sid))

    def session_view(self, sid):
        s = self._saved(sid)
        turns = [{"id": t["id"], "seq": t["seq"], "role": t["role"], "text": t["text"], "delivery": t["delivery"],
                  "created_utc": t["created_utc"], "route": t["route"]}
                 for t in srepo.list_turns(self.ctl.store, sid)]
        review = None
        if s["state"] == "ended":
            if sid in self.review_failed:
                review = "failed"
            else:
                review = "drafting" if self.ctl.review_job is not None else "waiting"
        commit = None
        c = session_commit.latest(self.ctl.store, sid) if s["state"] == "reviewed" else None
        if c is not None:
            rec = c["record"]
            commit = {"summary": c["summary"], "contexts": [x["name"] for x in rec.get("contexts", [])],
                      "notes": len(rec.get("notes", [])), "milestones": len(rec.get("milestones", [])),
                      "undone": bool(c["undone_utc"])}
        return {"session": {"id": s["id"], "title": s["title"], "state": s["state"], "feeling": s["feeling"],
                            "depth": s["depth"], "approach": s["approach"], "updated_utc": s["updated_utc"],
                            "context_ids": json.loads(s.get("context_ids") or "[]"),
                            "mode": s.get("mode") or "formal",
                            "style": yapping.resolve(s.get("yap_style")).id if s.get("mode") == "yapping" else None,
                            "route": s.get("route") or "local"},
                "turns": turns, "busy": self._busy(sid), "review": review, "commit": commit,
                "remote": self._remote_view(sid)}

    def _remote_view(self, sid):
        """Where a remote-assisted turn of this session stands: preparing, waiting for the phone's review
        (with the exact request), waiting for review on the PC, or nothing; plus the last failure."""
        ctl = self.ctl
        spec = providers.spec(ctl.session_provider_id(sid))
        out = {"state": None, "provider": spec.label if spec else "", "request": None,
               "error": self.remote_error.get(sid)}
        p = ctl.prepared
        if ctl.current.id != sid:
            return out
        if ctl.preparing is not None:
            out["state"] = "preparing"
        elif p is not None and p.session_key is ctl.current:
            if p.origin == "phone":
                out["state"] = "review"
                out["request"] = {"text": p.request.render(), "sections": [
                    {"key": x.key, "title": x.title, "text": x.text, "removable": x.removable}
                    for x in p.request.sections]}
            else:
                out["state"] = "review_on_pc"
        return out

    # ------------------------------------------------------------------ acting
    def _idle(self):
        ctl = self.ctl
        if ctl.pending is not None or ctl.preparing is not None:
            raise RuntimeError("A reply is already being prepared. Wait for it or stop it.")
        if ctl.prepared is not None:
            raise RuntimeError("A remote request is waiting for review. Send or cancel it first.")
        if ctl.review_job is not None:
            raise RuntimeError("A summary is being written. Try again in a moment.")

    def _make_current(self, sid):
        """Switches the PC to this session (None: a new saved one)."""
        ctl = self.ctl
        if sid is not None and ctl.current.id == sid:
            return
        if ctl.prepared is not None:
            raise RuntimeError("A remote message is waiting for your review on the PC.")
        self.before_switch()
        if sid is None:
            ctl.new_session("saved")
        else:
            ctl.open_session(sid)

    @staticmethod
    def _settings(feeling, depth, approach=None):
        if approach is not None and not (isinstance(approach, str) and approaches.is_known(approach)):
            raise ValueError("Unknown reflection approach.")
        try:
            return (Feeling(feeling) if feeling is not None else None,
                    Depth(depth) if depth is not None else None, approach)
        except ValueError:
            raise ValueError("Unknown feeling or depth.") from None

    def _context_ids(self, context_ids):
        if context_ids is None:
            return None
        if not isinstance(context_ids, list) or not all(isinstance(c, str) for c in context_ids):
            raise ValueError("Contexts must be a list of IDs.")
        known = {c["id"] for c in self.ctl.contexts()}
        if any(c not in known for c in context_ids):
            raise ValueError("One of those contexts no longer exists.")
        return list(dict.fromkeys(context_ids))

    def _apply_contexts(self, wanted):
        ctl = self.ctl
        for cid in list(ctl.current.context_ids):
            if cid not in wanted:
                ctl.unselect_context(cid)
        for cid in wanted:
            ctl.select_context(cid)

    @staticmethod
    def _style(style):
        if style is not None and not (isinstance(style, str) and yapping.is_known(style)):
            raise ValueError("Unknown yapping style.")
        return style

    def send(self, sid, text, feeling=None, depth=None, context_ids=None, approach=None, mode=None, style=None,
             route=None):
        """A message in a session; sid None starts a new saved session, formal unless mode is "yapping". In a
        remote-assisted session (or with route "remote") the PC prepares a remote request instead of a local
        reply: the result has "remote" True and no turn yet; the turn appears once the request is sent."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Write a message first.")
        text = text.strip()
        if len(text) > MAX_MESSAGE:
            raise ValueError(f"Messages can be up to {MAX_MESSAGE} characters.")
        feeling, depth, approach = self._settings(feeling, depth, approach)
        style = self._style(style)
        context_ids = self._context_ids(context_ids)
        if mode is not None and (sid is not None or mode not in yapping.MODES):
            raise ValueError("A mode can only be chosen for a new session: formal or yapping.")
        yap = mode == "yapping"
        if sid is not None:
            s = self._saved(sid)
            if s["state"] in ("ended", "reviewed"):
                raise ValueError("This session has ended. Continue it to keep talking.")
            yap = s.get("mode") == "yapping"
        elif feeling is None and not yap:
            raise ValueError("Choose a feeling before the first message.")
        if style is not None and not yap:
            raise ValueError("Only yapping sessions have a style.")
        if route is not None and route not in ("local", "remote"):
            raise ValueError("The route is local or remote.")
        self._idle()
        self._make_current(sid)
        ctl = self.ctl
        if sid is None and yap:
            ctl.set_mode("yapping")
        if feeling or depth or approach or style:
            ctl.set_settings(feeling=feeling, depth=depth, approach=approach, style=style)
        if context_ids is not None:
            self._apply_contexts(context_ids)
        if route is not None:
            ctl.set_route(route)
        if ctl.current.route == "remote":
            reason = ctl.remote_block_reason()
            if reason:
                raise ValueError(reason)
            if ctl.current.settings.feeling is None and ctl.current.mode != "yapping":
                raise ValueError("Choose a feeling before the first message.")
            ctl.set_draft(text)                    # gives a new session its row, so the phone can follow it
            ctl.prepare_remote(text, origin="phone")
            return {"session_id": ctl.current.id, "turn_id": None, "danger": safety.danger_cue(text), "remote": True}
        result = ctl.send(text)
        return {"session_id": ctl.current.id, "turn_id": result["turn_id"], "danger": result["danger"],
                "remote": False}

    def _phone_review(self, sid):
        self._saved(sid)
        ctl, p = self.ctl, self.ctl.prepared
        if p is None or p.origin != "phone" or p.session_key is not ctl.current or ctl.current.id != sid:
            raise ValueError("No remote request is waiting for the phone's review.")
        return p

    def approve(self, sid, remove=()):
        """Sends the waiting remote request as shown on the phone, without the blocks named in `remove`."""
        if not isinstance(remove, list) or not all(isinstance(k, str) for k in remove):
            raise ValueError("Name the blocks to leave out as a list.")
        request = self._phone_review(sid).request
        for key in remove:
            request = request.without(key)         # blocks that can't be removed (the message) stay
        result = self.ctl.approve_remote(request)
        return {"session_id": sid, "turn_id": result["turn_id"], "danger": result["danger"]}

    def decline(self, sid):
        """Nothing is sent; the message comes back to the phone's composer."""
        p = self._phone_review(sid)
        self.ctl.decline_remote()
        srepo.set_draft(self.ctl.conn_for(sid), sid, "")
        return {"text": p.text}

    def stop(self, sid):
        self._saved(sid)
        if self._busy(sid):
            self.ctl.stop()
        return {}

    def end(self, sid):
        """End session: the local model writes the summary and the commit to contexts and goals in the
        background; a summary that failed or never finished is started again. A yapping session is just
        closed: nothing is written."""
        s = self._saved(sid)
        if s["state"] == "reviewed":
            raise ValueError("This session is already saved.")
        if s["state"] == "draft":
            raise ValueError("There is nothing to end yet.")
        self._idle()
        self.review_failed.pop(sid, None)
        if s["state"] == "ended":
            self.ctl.start_draft(sid, s["revision"])
        else:
            self._make_current(sid)
            self.ctl.end_session()
        return {}

    def set_options(self, sid, feeling=None, depth=None, context_ids=None, approach=None, style=None,
                    route=None):
        """Session options for an open session; they apply from the next message."""
        s = self._saved(sid)
        if s["state"] in ("ended", "reviewed"):
            raise ValueError("This session has ended. Continue it to change its options.")
        feeling, depth, approach = self._settings(feeling, depth, approach)
        if self._style(style) is not None and s.get("mode") != "yapping":
            raise ValueError("Only yapping sessions have a style.")
        context_ids = self._context_ids(context_ids)
        if route is not None and route not in ("local", "remote"):
            raise ValueError("The route is local or remote.")
        if self.ctl.current.id != sid:
            self._idle()
            self._make_current(sid)
        if feeling or depth or approach or style:
            self.ctl.set_settings(feeling=feeling, depth=depth, approach=approach, style=style)
        if context_ids is not None:
            self._apply_contexts(context_ids)
        if route is not None:
            self.ctl.set_route(route)              # ValueError with the reason when remote can't be used
        return {}

    def undo(self, sid):
        """Reverses the latest commit's changes to contexts and goals; the summary stays."""
        self._saved(sid)
        out = self.ctl.undo_commit(sid)
        return {"restored": out["restored"], "kept": out["kept"], "notes": out["notes"],
                "milestones": out["milestones"]}

    # ------------------------------------------------------------------ settings
    def settings(self):
        ctl = self.ctl
        return {"approaches": [{"id": a.id, "label": a.label, "term": a.term, "description": a.description}
                               for a in approaches.APPROACHES],
                "yapping_styles": [{"id": s.id, "label": s.label, "description": s.description}
                                   for s in yapping.STYLES],
                "default_approach": ctl.default_approach(), "model": ctl.pref("model"),
                "models": list(ctl.available_models), "model_status": ctl.model_status,
                "remote": self._remote_settings()}

    def _remote_settings(self):
        """The remote provider chosen on the PC (Settings → Providers) and whether it can be used."""
        ctl = self.ctl
        spec = providers.spec(ctl.remote_provider_id())
        if spec is None:
            return {"provider": "", "available": False,
                    "reason": "Choose a remote provider on the PC under Settings → Providers."}
        av = ctl.provider_status.get(spec.id)
        if av is not None and not av.ok:
            return {"provider": spec.label, "available": False, "reason": f"{spec.label} is unavailable: {av.reason}"}
        return {"provider": spec.label, "available": True, "reason": ""}

    def set_settings(self, default_approach=None, model=None):
        """The default approach for new sessions, and the local model (one Ollama has installed)."""
        ctl = self.ctl
        if default_approach is not None and not (isinstance(default_approach, str)
                                                 and approaches.is_known(default_approach)):
            raise ValueError("Unknown reflection approach.")
        if model is not None:
            if not isinstance(model, str) or model not in ctl.available_models:
                raise ValueError("Choose one of the models installed in Ollama on the PC.")
            if ctl.pending is not None or ctl.review_job is not None:
                raise RuntimeError("Wait for the reply or summary in progress before changing the model.")
        if default_approach is not None:
            ctl.set_default_approach(default_approach)
        if model is not None and model != ctl.pref("model"):
            ctl.set_pref("model", model)
            ctl.model_status = "checking"
            ctl.check_model()
        self.settings_changed()
        return self.settings()

    # ------------------------------------------------------------------ contexts and goals
    def planning(self):
        ctl = self.ctl
        contexts = [{"id": c["id"], "name": c["name"], "body": c["body"], "updated_utc": c["updated_utc"]}
                    for c in ctl.contexts()]
        goals = []
        for d in ctl.goal_details(ctl.goals(include_closed=False)):
            g = d["goal"]
            goals.append({
                "id": g["id"], "title": g["text"], "outcome": g["outcome"], "status": g["status"],
                "pinned": bool(g["pinned"]), "context_ids": goals_repo.goal_context_ids(ctl.store, g["id"]),
                "milestones": [{"id": m["id"], "title": m["title"], "criteria": m["criteria"],
                                "met": m["status"] == "met"} for m in d["milestones"]],
                "notes": [{"id": n["id"], "kind": n["kind"], "note": n["note"], "date": n["entry_date"]}
                          for n in d["notes"]],
                "progress": {k: d["summary"][k] for k in ("met", "total", "all_met", "label")}})
        return {"contexts": contexts, "goals": goals}

    def set_milestone(self, milestone_id, met):
        if not isinstance(met, bool):
            raise ValueError("Say whether the milestone is met.")
        m = goals_repo.get_milestone(self.ctl.store, milestone_id) if isinstance(milestone_id, str) else None
        if m is None:
            raise KeyError(milestone_id)
        summary = self.ctl.set_milestone_status(milestone_id, "met" if met else "open")
        return {k: summary[k] for k in ("met", "total", "all_met", "label")}

    def continue_session(self, sid):
        s = self._saved(sid)
        if s["state"] != "reviewed":
            raise ValueError("Only a finished session can be continued.")
        self.ctl.continue_session(sid)
        return {}
