"""Session summary and review: edit the draft summary, then approve, edit or discard each proposal.

Approve only stages a decision. Finish review commits every approved item together; only then do
the progress panel and future context change. Every edit is saved to the draft immediately.
"""
import tkinter as tk
from tkinter import ttk

from app.memory_repo import ReviewConflict
from app.ui.pages import page_header
from app.ui.widgets import ScrollPage, WrapLabel, clear

KIND_TITLES = {"pattern": "Pattern", "preference": "Preference", "helpful_strategy": "Helpful strategy",
               "unhelpful_strategy": "Unhelpful strategy", "next_step": "Next step", "progress": "Progress",
               "setback": "Setback", "context_update": "Context update", "goal_new": "New goal", "goal_update": "Goal change",
               "goal_status": "Goal status", "goal_complete": "Complete goal", "goal_delete": "Delete goal",
               "milestone_status": "Milestone met", "goal_note": "Goal note"}
STRUCTURED = ("context_update", "goal_new", "goal_update", "milestone_status", "goal_note", "goal_status",
              "goal_complete", "goal_delete")
FAIL_TEXT = {"unavailable": "The local model isn't running, so no draft could be made.",
             "model_missing": "The selected local model isn't installed.",
             "malformed": "The local model returned a draft the app couldn't read.",
             "stopped": "Drafting was stopped.", "failed": "The draft summary couldn't be made."}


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
        self.sid = None
        self.summary_text = None
        self.proposals = []

    # ------------------------------------------------------------------ state machine
    def refresh(self):
        t, body = self.theme, self.body
        clear(body)
        s = self.ctl.session()
        self.sid = s["id"] if s else None
        pad = {"padx": t.s(24)}
        if s is None or s["state"] in ("draft", "open"):
            WrapLabel(body, text="A draft summary becomes available after you end the session. Ending pauses "
                                 "the transcript while you decide what, if anything, is remembered and which "
                                 "context updates to apply. Afterwards you can continue the session.",
                      style="Muted.TLabel").pack(fill="x", pady=(t.s(20), t.s(10)), **pad)
            if s and s["state"] == "open":
                ttk.Button(body, text="End session", style="Accent.TButton",
                           command=self.app.conversation.end_session).pack(anchor="w", **pad)
            return
        if s["state"] == "reviewed":
            self._show_reviewed(s)
            return
        draft = self.ctl.review_draft(s["id"])
        if draft is None or draft["status"] != "pending":
            code = self.failed.get(s["id"])
            if code:
                self._show_failed(code)
            elif self.ctl.review_job is not None:
                ttk.Label(body, text="Preparing draft summary…", style="Heading.TLabel").pack(
                    anchor="w", pady=(t.s(20), t.s(6)), **pad)
                WrapLabel(body, text="The local model is reading this session. The transcript stays readable "
                                     "in the conversation.", style="Muted.TLabel").pack(fill="x", **pad)
                ttk.Button(body, text="Stop and write it myself", command=self._stop_draft).pack(
                    anchor="w", pady=t.s(10), **pad)
            else:
                self._show_failed("failed")
            return
        self._show_review(s, draft)

    def _show_reviewed(self, s):
        t, body = self.theme, self.body
        tk.Label(body, image=t.image("session-complete"), bd=0).pack(pady=(t.s(20), t.s(8)))
        t.paint(body.winfo_children()[-1], bg="background")
        ttk.Label(body, text=s["title"], style="Heading.TLabel").pack(anchor="w", padx=t.s(24))
        WrapLabel(body, text=s["summary"] or "Closed without a summary.", style="TLabel").pack(
            fill="x", padx=t.s(24), pady=t.s(8))
        remote = " The Claude or Codex conversation is kept, so it picks up where it left off." \
            if s.get("provider_conversation") else ""
        WrapLabel(body, text="Saved. Approved items, including context updates, now apply to future conversations. "
                             "You can continue this session at any time; the next End session reviews only what "
                             "comes after this point." + remote, style="Muted.TLabel").pack(fill="x", padx=t.s(24))
        ttk.Button(body, text="Continue session", style="Accent.TButton", command=self._continue).pack(
            anchor="w", padx=t.s(24), pady=t.s(12))

    def _show_failed(self, code):
        t, body = self.theme, self.body
        ttk.Label(body, text=FAIL_TEXT.get(code, FAIL_TEXT["failed"]), style="Heading.TLabel").pack(
            anchor="w", padx=t.s(24), pady=(t.s(20), t.s(10)))
        row = t.frame(body)
        row.pack(fill="x", padx=t.s(24))
        ttk.Button(row, text="Retry", style="Accent.TButton", command=self._retry).pack(side="left")
        ttk.Button(row, text="Write summary myself", command=self._write_myself).pack(side="left",
                                                                                     padx=(t.s(8), 0))
        ttk.Button(row, text="Close without summary or memory", command=self._close_without).pack(
            side="left", padx=(t.s(8), 0))
        ttk.Button(body, text="Return to chat", style="Link.TButton", command=self._return_to_chat).pack(
            anchor="w", padx=t.s(18), pady=t.s(10))

    def _show_review(self, s, draft):
        t, body = self.theme, self.body
        self.proposals = list(draft["proposals"])
        session_only = s["persistence"] == "session_only"
        if s.get("summary"):
            ttk.Label(body, text="Saved earlier in this session", style="Heading.TLabel").pack(
                anchor="w", padx=t.s(24), pady=(t.s(16), t.s(4)))
            WrapLabel(body, text=s["summary"], style="Muted.TLabel").pack(fill="x", padx=t.s(24))
        ttk.Label(body, text="Draft summary" + (" of what came since" if s.get("summary") else ""),
                  style="Heading.TLabel").pack(anchor="w", padx=t.s(24), pady=(t.s(16), t.s(4)))
        WrapLabel(body, text="Edit freely. Saving a summary alone creates no memory.", style="Muted.TLabel").pack(
            fill="x", padx=t.s(24))
        self.summary_text = tk.Text(body, height=5, wrap="word", relief="flat", highlightthickness=1,
                                    font=t.fonts["body"], padx=t.s(10), pady=t.s(8), undo=True)
        t.paint(self.summary_text, bg="background", fg="text", insertbackground="text",
                highlightbackground="border", highlightcolor="focus")
        self.summary_text.insert("1.0", draft["summary"])
        self.summary_text.pack(fill="x", padx=t.s(24), pady=t.s(6))
        self.summary_text.bind("<FocusOut>", lambda e: self._save())

        ttk.Label(body, text="Proposed for future conversations", style="Heading.TLabel").pack(
            anchor="w", padx=t.s(24), pady=(t.s(16), t.s(4)))
        if not self.proposals:
            WrapLabel(body, text="No proposals. You can finish the review with just the summary.",
                      style="Muted.TLabel").pack(fill="x", padx=t.s(24))
        self.rows = t.frame(body)
        self.rows.pack(fill="x")
        for i, p in enumerate(self.proposals):
            self._proposal_row(i, p)

        footer = t.frame(body)
        footer.pack(fill="x", padx=t.s(24), pady=(t.s(20), t.s(24)))
        approved = sum(p.decision == "approved" for p in self.proposals)
        undecided = sum(p.decision == "undecided" for p in self.proposals)
        label = "Save selected items to device" if session_only else "Finish review"
        self.finish_btn = ttk.Button(footer, text=f"{label} ({approved} to save)", style="Accent.TButton",
                                     command=self._finish)
        self.finish_btn.pack(side="left")
        if undecided:
            self.finish_btn.state(["disabled"])
        ttk.Button(footer, text="Review later", command=self.app.back_to_conversation).pack(
            side="left", padx=(t.s(8), 0))
        ttk.Button(footer, text="Return to chat", style="Link.TButton", command=self._return_to_chat).pack(
            side="right")
        hint = f"{undecided} item(s) still need Approve or Discard." if undecided else \
            "Every item is decided."
        self.hint = ttk.Label(body, text=hint, style="Muted.TLabel")
        self.hint.pack(anchor="w", padx=t.s(24))

    def _proposal_row(self, i, p):
        t = self.theme
        role = {"approved": "panel", "discarded": "background", "undecided": "background"}[p.decision]
        card = t.frame(self.rows, role, highlightthickness=1)
        t.paint(card, highlightbackground="accent" if p.decision == "approved" else "border")
        card.pack(fill="x", padx=t.s(24), pady=t.s(5))
        pre = "Panel." if role == "panel" else ""
        top = t.frame(card, role)
        top.pack(fill="x", padx=t.s(12), pady=(t.s(8), 0))
        origin = "Your statement" if p.origin == "user_statement" else "Model suggestion"
        info = self.ctl.describe_proposal({"kind": p.kind, "payload": p.payload}) if p.kind in STRUCTURED else None
        heading = info["title"] if info else KIND_TITLES[p.kind]
        ttk.Label(top, text=f"{heading} · {origin}", style=f"{pre}Muted.TLabel").pack(side="left")
        state = {"approved": "✓ Approved", "discarded": "Discarded", "undecided": "Undecided"}[p.decision]
        ttk.Label(top, text=state, style=f"{pre}Muted.TLabel").pack(side="right")
        editable = p.kind in ("context_update", "goal_note") or p.kind not in STRUCTURED
        if p.kind in STRUCTURED and not editable:
            WrapLabel(card, text=info["detail"], style=f"{pre}TLabel").pack(fill="x", padx=t.s(12), pady=t.s(6))
        if p.kind == "context_update" and p.payload.get("change") == "replace":
            WrapLabel(card, text=f"Replaces: “{p.payload['replaces']}”", style=f"{pre}Muted.TLabel").pack(
                fill="x", padx=t.s(12), pady=(t.s(4), 0))
        entry = ttk.Entry(card, font=t.fonts["label"])
        entry.insert(0, p.payload.get("text", p.text) if p.kind in ("context_update", "goal_note") else p.text)
        if editable:
            entry.pack(fill="x", padx=t.s(12), pady=t.s(6))
        if p.decision == "discarded":
            entry.state(["disabled"])
        stale = bool(info and info["stale"])
        if stale and p.kind != "context_update":
            WrapLabel(card, style=f"{pre}TLabel", text="The goal or milestone this refers to has changed since, so "
                      "it can't be applied. Discard it, or make the change on the Goals page.").pack(
                fill="x", padx=t.s(12))
        elif stale:
            warn = t.frame(card, role)
            warn.pack(fill="x", padx=t.s(12))
            WrapLabel(warn, style=f"{pre}TLabel", text=(
                "This context was edited after the suggestion was made, so it can't be applied as it is. Look at the "
                "current text, then review the suggestion against it.")).pack(fill="x")
            ctx = self.ctl.context(p.payload["context_id"])
            if ctx:
                WrapLabel(warn, text=f"Current text: {ctx['body'] or '(empty)'}", style=f"{pre}Muted.TLabel").pack(
                    fill="x")
            ttk.Button(warn, text="Review against the current version", style=f"{pre}Link.TButton",
                       command=lambda: self._rebase(p.id)).pack(anchor="w")

        def commit_text(_e=None):
            new = entry.get().strip()
            cur = self.proposals[i]
            if not new or not editable:
                return
            if cur.kind in ("context_update", "goal_note"):
                if new != cur.payload.get("text"):
                    import json
                    self.proposals[i] = cur.replace(text=new, data=json.dumps({**cur.payload, "text": new}))
                    self._save()
            elif new != cur.text:
                self.proposals[i] = cur.replace(text=new)
                self._save()

        entry.bind("<FocusOut>", commit_text)
        entry.bind("<Return>", commit_text)
        actions = t.frame(card, role)
        actions.pack(fill="x", padx=t.s(12), pady=(0, t.s(8)))
        if p.kind in ("progress", "setback"):
            goals = [g for g in self.ctl.goals(include_closed=False)]
            if goals:
                names = {g["text"]: g["id"] for g in goals}
                pick = ttk.Combobox(actions, values=list(names), state="readonly", width=24,
                                    font=t.fonts["meta"])
                current = next((g["text"] for g in goals if g["id"] == p.goal_id), "")
                pick.set(current or "Choose goal")
                pick.pack(side="left", padx=(0, t.s(8)))
                pick.bind("<<ComboboxSelected>>", lambda e: self._set(i, goal_id=names[pick.get()]))
            else:
                ttk.Label(actions, text="Add a goal to keep this as progress.", style=f"{pre}Muted.TLabel").pack(
                    side="left")
        if p.source_turn_ids:
            ttk.Button(actions, text="View source", style=f"{pre}Link.TButton",
                       command=lambda: self.app.view_source(p.source_turn_ids[0])).pack(side="left")
        ttk.Button(actions, text="Discard", command=lambda: (commit_text(), self._set(i, decision="discarded"))
                   ).pack(side="right")
        approve = ttk.Button(actions, text="Approve", style="Accent.TButton",
                             command=lambda: (commit_text(), self._set(i, decision="approved")))
        approve.pack(side="right", padx=(0, t.s(8)))
        if (p.kind in ("progress", "setback") and not p.goal_id) or stale:
            approve.state(["disabled"])
        if p.kind == "goal_new" and not p.payload.get("context_ids"):
            approve.state(["disabled"])
            ttk.Label(actions, text="Needs a context: accept it from the chat with Adjust instead.",
                      style=f"{pre}Muted.TLabel").pack(side="left", padx=(t.s(8), 0))

    # ------------------------------------------------------------------ actions
    def _current_summary(self):
        return self.summary_text.get("1.0", "end-1c") if self.summary_text and \
            self.summary_text.winfo_exists() else ""

    def _save(self):
        if self.sid:
            self.ctl.save_review(self.sid, self._current_summary(), self.proposals)

    def _set(self, i, **changes):
        self.proposals[i] = self.proposals[i].replace(**changes)
        self._save()
        y = self.scroll.canvas.yview()[0]
        self.refresh()
        self.scroll.canvas.update_idletasks()
        self.scroll.canvas.yview_moveto(y)

    def _finish(self):
        try:
            result = self.ctl.finish_review(self.sid, self._current_summary(), self.proposals)
        except ReviewConflict as e:
            self.app.announce(f"Nothing was saved: {e}")
            self.refresh()
            return
        except ValueError as e:
            self.app.announce(str(e))
            return
        except Exception as e:  # disk full or interruption: the draft and edits are kept
            self.app.announce(f"Not saved: {e}. Your edits are kept; try again.")
            return
        saved = result["memories"] + result["progress"] + result.get("structured", 0)
        self.app.announce(f"Review finished. {saved} item(s) saved.")
        self.app.after_review()

    def _rebase(self, proposal_id):
        self._save()
        self.proposals = self.ctl.rebase_proposal(self.sid, proposal_id)
        self.app.announce("The suggestion now applies to the current version. Check it, then approve or discard.")
        self.refresh()

    def _retry(self):
        self.failed.pop(self.sid, None)
        s = self.ctl.session(self.sid)
        self.ctl.start_draft(self.sid, s["revision"])
        self.app.pump()
        self.refresh()

    def _stop_draft(self):
        if self.ctl.review_job:
            self.ctl.review_job.cancel()

    def _write_myself(self):
        self.failed.pop(self.sid, None)
        s = self.ctl.session(self.sid)
        self.ctl.write_summary_myself(self.sid, s["revision"])
        self.refresh()
        if self.summary_text:
            self.summary_text.focus_set()

    def _close_without(self):
        self.failed.pop(self.sid, None)
        self.ctl.close_without_review(self.sid)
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
        self.ctl.return_to_chat(self.sid)
        self.app.after_return_to_chat()

    # ------------------------------------------------------------------ controller events
    def on_review_event(self, event):
        if event.kind == "review_failed":
            self.failed[event.session_id] = event.data.get("code", "failed")
        else:
            self.failed.pop(event.session_id, None)
