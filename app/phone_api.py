"""Phone access: what a logged-in phone may do with the reflection data, as controller intents.

Every method runs on the UI thread (the HTTP server hands requests over through `phone_server.Bridge`), so the
controller stays the only owner of the database and its state. The phone sees saved sessions only:
session-only chats stay on the PC. It can read a session's transcript, talk in it, stop a reply, End session
(the same commit to contexts and goals as on the PC, undoable there) and continue a finished session.

The phone and the PC window are one user's two views of the same chat: when the phone talks in a session,
the PC switches to it. Replies from the phone always come from the local model; remote-assisted sends need
the reviewed preview on the PC.

Errors: ValueError is a bad request, KeyError an unknown session, RuntimeError a conflict (something is
already in progress).
"""
from app import session_commit
from app import sessions_repo as srepo
from app.domain import Depth, Feeling

MAX_MESSAGE = 8000


class PhoneApi:
    def __init__(self, ctl, before_switch=None):
        self.ctl = ctl
        self.before_switch = before_switch or (lambda: None)   # the PC window saves its composer draft
        self.review_failed = {}                                 # session ID -> code of the failed summary

    def on_event(self, event):
        """Called with every controller event (on the UI thread)."""
        if event.kind == "review_failed":
            self.review_failed[event.session_id] = event.data.get("code", "failed")
        elif event.kind == "review_ready":
            self.review_failed.pop(event.session_id, None)

    # ------------------------------------------------------------------ reading
    def list_sessions(self):
        return [{"id": s["id"], "title": s["title"], "state": s["state"], "updated_utc": s["updated_utc"],
                 "summary": s["summary"] or ""}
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
                  "created_utc": t["created_utc"]}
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
                            "depth": s["depth"], "approach": s["approach"], "updated_utc": s["updated_utc"]},
                "turns": turns, "busy": self._busy(sid), "review": review, "commit": commit}

    # ------------------------------------------------------------------ acting
    def _idle(self):
        ctl = self.ctl
        if ctl.pending is not None or ctl.preparing is not None:
            raise RuntimeError("A reply is already being prepared. Wait for it or stop it.")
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

    def send(self, sid, text, feeling=None, depth=None):
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Write a message first.")
        text = text.strip()
        if len(text) > MAX_MESSAGE:
            raise ValueError(f"Messages can be up to {MAX_MESSAGE} characters.")
        try:
            feeling = Feeling(feeling) if feeling is not None else None
            depth = Depth(depth) if depth is not None else None
        except ValueError:
            raise ValueError("Unknown feeling or depth.") from None
        if sid is not None:
            s = self._saved(sid)
            if s["state"] in ("ended", "reviewed"):
                raise ValueError("This session has ended. Continue it to keep talking.")
        elif feeling is None:
            raise ValueError("Choose a feeling before the first message.")
        self._idle()
        self._make_current(sid)
        ctl = self.ctl
        if feeling or depth:
            ctl.set_settings(feeling=feeling, depth=depth)
        result = ctl.send(text)
        return {"session_id": ctl.current.id, "turn_id": result["turn_id"], "danger": result["danger"]}

    def stop(self, sid):
        self._saved(sid)
        if self._busy(sid):
            self.ctl.stop()
        return {}

    def end(self, sid):
        """End session: the local model writes the summary and the commit to contexts and goals in the
        background; a summary that failed or never finished is started again."""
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

    def continue_session(self, sid):
        s = self._saved(sid)
        if s["state"] != "reviewed":
            raise ValueError("Only a finished session can be continued.")
        self.ctl.continue_session(sid)
        return {}
