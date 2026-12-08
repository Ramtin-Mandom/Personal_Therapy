"""Session summary: what End session committed, and the way back into the session.

End session is a commit with nothing to approve item by item. The local model writes a detailed summary and
the conversation's resolution for each context and goal, and the app saves it all at once
(app/session_commit.py). This page shows what was saved, offers Undo for the changes to contexts and goals,
and Continue session. A session-only chat asks once before anything is written to this device.
"""
import tkinter as tk
from tkinter import ttk

from app.ui.pages import page_header
from app.ui.widgets import ScrollPage, WrapLabel, clear

FAIL_TEXT = {"unavailable": "The local model isn't running, so the summary couldn't be written.",
             "model_missing": "The selected local model isn't installed.",
             "malformed": "The local model returned a summary the app couldn't read.",
             "stopped": "Writing the summary was stopped.", "failed": "The summary couldn't be written."}


class ReviewPage:
    def __init__(self, parent, app):
        self.app, self.ctl, self.theme = app, app.ctl, app.theme
        t = self.theme
        self.frame = t.frame(parent)
        page_header(self, "Session summary")
        self.scroll = ScrollPage(self.frame, t, max_width=t.s(760))
        self.scroll.outer.pack(fill="both", expand=True)
        self.body = self.scroll.body
        self.failed = {}          # session id -> failure code for the current revision
        self.writing = set()      # sessions where the user chose to write the summary themself
        self.sid = None

    # ------------------------------------------------------------------ state machine
    def refresh(self):
        clear(self.body)
        s = self.ctl.session()
        self.sid = s["id"] if s else None
        if s and s.get("mode") == "yapping":
            return self._para("This is a yapping session. Closing it writes nothing: no summary and no changes "
                              "to your contexts or goals.", "Muted.TLabel")
        if s is None or s["state"] in ("draft", "open"):
            return self._show_open(s)
        if s["state"] == "reviewed":
            return self._show_committed(s)
        if self.sid in self.writing:
            return self._show_write_myself()
        pending = self.ctl.pending_commit(self.sid)
        if pending is not None:
            return self._show_session_only(pending)
        code = self.failed.get(self.sid)
        if code:
            return self._show_failed(code)
        if self.ctl.review_job is not None:
            return self._show_writing()
        return self._show_failed("failed")

    def _pad(self):
        return {"padx": self.theme.s(24)}

    def _heading(self, text, top=16):
        ttk.Label(self.body, text=text, style="Heading.TLabel").pack(
            anchor="w", pady=(self.theme.s(top), self.theme.s(4)), **self._pad())

    def _para(self, text, style="TLabel"):
        WrapLabel(self.body, text=text, style=style).pack(fill="x", pady=(0, self.theme.s(4)), **self._pad())

    def _show_open(self, s):
        self._para("Ending the session saves it like a commit: a detailed summary, and what came out of the "
                   "conversation added to your contexts and goals. There's nothing to approve item by item, and "
                   "you can undo it or continue the session afterwards.", "Muted.TLabel")
        if s and s["state"] == "open":
            ttk.Button(self.body, text="End session", style="Accent.TButton",
                       command=self.app.conversation.end_session).pack(anchor="w", pady=self.theme.s(8),
                                                                       **self._pad())

    def _show_writing(self):
        self._heading("Writing the summary…", top=20)
        self._para("The local model is reading this session and noting what changed for your contexts and goals. "
                   "It's saved as soon as it's ready. The transcript stays readable in the conversation.",
                   "Muted.TLabel")
        row = self.theme.frame(self.body)
        row.pack(fill="x", pady=self.theme.s(10), **self._pad())
        ttk.Button(row, text="Stop and write it myself", command=self._stop_and_write).pack(side="left")
        ttk.Button(row, text="Return to chat", style="Link.TButton", command=self._return_to_chat).pack(
            side="left", padx=(self.theme.s(8), 0))

    def _show_failed(self, code):
        t = self.theme
        self._heading(FAIL_TEXT.get(code, FAIL_TEXT["failed"]), top=20)
        self._para("Nothing was saved yet.", "Muted.TLabel")
        row = t.frame(self.body)
        row.pack(fill="x", pady=(t.s(6), 0), **self._pad())
        ttk.Button(row, text="Retry", style="Accent.TButton", command=self._retry).pack(side="left")
        ttk.Button(row, text="Write summary myself", command=self._write_myself).pack(side="left", padx=(t.s(8), 0))
        ttk.Button(row, text="End without a summary", command=self._close_without).pack(side="left",
                                                                                        padx=(t.s(8), 0))
        ttk.Button(self.body, text="Return to chat", style="Link.TButton", command=self._return_to_chat).pack(
            anchor="w", pady=t.s(10), padx=t.s(18))

    def _show_write_myself(self):
        t = self.theme
        self._heading("Your summary", top=20)
        self._para("It's saved as this session's summary. Your contexts and goals aren't changed; edit them on "
                   "their pages if you want to.", "Muted.TLabel")
        box = tk.Text(self.body, height=10, wrap="word", relief="flat", highlightthickness=1, font=t.fonts["body"],
                      padx=t.s(10), pady=t.s(8), undo=True)
        t.paint(box, bg="background", fg="text", insertbackground="text", highlightbackground="border",
                highlightcolor="focus")
        box.pack(fill="x", pady=t.s(6), **self._pad())
        box.focus_set()
        row = t.frame(self.body)
        row.pack(fill="x", **self._pad())

        def save():
            text = box.get("1.0", "end-1c").strip()
            if not text:
                self.app.announce("Write the summary first, or choose End without a summary.")
                return
            self.writing.discard(self.sid)
            self._done(lambda: self.ctl.write_summary_myself(self.sid, text), "Summary saved")

        ttk.Button(row, text="Save summary", style="Accent.TButton", command=save).pack(side="left")
        ttk.Button(row, text="Cancel", command=lambda: (self.writing.discard(self.sid), self.refresh())).pack(
            side="left", padx=(t.s(8), 0))

    def _show_session_only(self, draft):
        t = self.theme
        self._heading("Save this session-only chat to your contexts?", top=20)
        self._para("This chat isn't kept on this device, but your contexts and goals are. Saving adds what's "
                   "below to them; the summary itself stays only until you close the app.", "Muted.TLabel")
        self._draft_preview(draft)
        row = t.frame(self.body)
        row.pack(fill="x", pady=(t.s(16), t.s(24)), **self._pad())
        ttk.Button(row, text="Save to this device", style="Accent.TButton",
                   command=lambda: self._done(lambda: self.ctl.save_pending_commit(self.sid), "Saved")).pack(
            side="left")
        ttk.Button(row, text="Don't save", command=self._close_without).pack(side="left", padx=(t.s(8), 0))
        ttk.Button(row, text="Return to chat", style="Link.TButton", command=self._return_to_chat).pack(side="right")

    def _draft_preview(self, draft):
        if draft.summary:
            self._heading("Summary")
            for para in draft.summary.split("\n\n"):
                self._para(para)
        if draft.contexts:
            self._heading("Added to contexts")
            for c in draft.contexts:
                self._para(f"{c['name']}: {c['text']}")
        if draft.goals:
            self._heading("Goals")
            for g in draft.goals:
                met = f" (milestones to mark met: {len(g['met'])})" if g["met"] else ""
                self._para(f"{g['name']}: {g['note'] or 'progress'}{met}")

    def _show_committed(self, s):
        t = self.theme
        tk.Label(self.body, image=t.image("session-complete"), bd=0).pack(pady=(t.s(20), t.s(8)))
        t.paint(self.body.winfo_children()[-1], bg="background")
        ttk.Label(self.body, text=s["title"], style="Heading.TLabel").pack(anchor="w", **self._pad())
        commit = self.ctl.last_commit(s["id"])
        rec = commit["record"] if commit else {}
        if s["summary"]:
            for para in s["summary"].split("\n\n"):
                self._para(para)
        else:
            self._para("Ended without a summary.", "Muted.TLabel")
        if rec.get("contexts"):
            self._heading("Added to your contexts")
            for c in rec["contexts"]:
                self._para(f"{c['name']}: {c['text']}")
        if rec.get("notes") or rec.get("milestones"):
            self._heading("Goals")
            for n in rec.get("notes", []):
                self._para(f"{n['goal']}: {n['text']}")
            for m in rec.get("milestones", []):
                self._para(f"✓ Milestone met: {m['title']} ({m['goal']})")
        quiet = []
        if rec.get("unconfirmed"):
            n = len(rec["unconfirmed"])
            quiet.append(f"{n} suggestion{'s' if n != 1 else ''} from the chat you didn't confirm "
                         f"{'were' if n != 1 else 'was'} left out.")
        quiet += [f"Not saved: {x}." for x in rec.get("skipped", [])]
        if commit and commit["undone_utc"]:
            quiet.append("The changes to contexts and goals from this commit were undone.")
        for q in quiet:
            self._para(q, "Muted.TLabel")
        self._para("You can continue this session at any time; the next End session covers only what comes "
                   "after this point." + (" The Claude or Codex conversation is kept, so it picks up where it left "
                                          "off." if s.get("provider_conversation") else ""), "Muted.TLabel")
        row = t.frame(self.body)
        row.pack(fill="x", pady=(t.s(12), t.s(24)), **self._pad())
        ttk.Button(row, text="Continue session", style="Accent.TButton", command=self._continue).pack(side="left")
        changed = rec.get("contexts") or rec.get("notes") or rec.get("milestones")
        if commit and changed and not commit["undone_utc"]:
            ttk.Button(row, text="Undo changes to contexts and goals", command=self._undo).pack(
                side="left", padx=(t.s(8), 0))
        if rec.get("contexts"):
            ttk.Button(row, text="Open contexts", style="Link.TButton",
                       command=lambda: self.app.show_page("contexts")).pack(side="left", padx=(t.s(8), 0))

    # ------------------------------------------------------------------ actions
    def _done(self, action, message):
        try:
            action()
        except Exception as e:  # noqa: BLE001 - a disk error or a changed session: nothing was written
            self.app.announce(f"Not saved: {e}")
            self.refresh()
            return
        self.app.announce(message)
        self.app.after_review()

    def _retry(self):
        self.failed.pop(self.sid, None)
        self.ctl.start_draft(self.sid, self.ctl.session(self.sid)["revision"])
        self.app.pump()
        self.refresh()

    def _stop_and_write(self):
        self.writing.add(self.sid)
        if self.ctl.review_job:
            self.ctl.review_job.cancel()
        self.refresh()

    def _write_myself(self):
        self.failed.pop(self.sid, None)
        self.writing.add(self.sid)
        self.refresh()

    def _close_without(self):
        self.failed.pop(self.sid, None)
        self._done(lambda: self.ctl.close_without_summary(self.sid), "Session ended without a summary")

    def _undo(self):
        try:
            out = self.ctl.undo_commit(self.sid)
        except ValueError as e:
            self.app.announce(str(e))
            return
        msg = "Undone."
        if out["kept"]:
            msg += f" Edited since, so kept as they are: {', '.join(out['kept'])}."
        self.app.announce(msg)
        self.app.after_review()

    def _continue(self):
        try:
            self.ctl.continue_session(self.sid)
        except ValueError as e:
            self.app.announce(str(e))
            return
        self.app.announce("Session continued. Write when you're ready.")
        self.app.after_return_to_chat()
        self.app.conversation.focus_composer()

    def _return_to_chat(self):
        self.failed.pop(self.sid, None)
        self.writing.discard(self.sid)
        self.ctl.return_to_chat(self.sid)
        self.app.after_return_to_chat()

    # ------------------------------------------------------------------ controller events
    def on_review_event(self, event):
        if event.kind == "review_failed":
            code = event.data.get("code", "failed")
            if not (code == "stopped" and event.session_id in self.writing):
                self.failed[event.session_id] = code
        else:
            self.failed.pop(event.session_id, None)
