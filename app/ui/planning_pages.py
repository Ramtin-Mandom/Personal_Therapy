"""Centre pages for planning: Contexts, Goals (with milestones and notes), Progress and Achievements."""
import tkinter as tk
from datetime import date
from tkinter import messagebox, simpledialog, ttk

from app.contexts_repo import ContextConflict, ContextInUse
from app.timefmt import day_label
from app.ui.pages import page_header
from app.ui.widgets import ScrollPage, WrapLabel, clear

STATUS_LABELS = {"active": "Active", "paused": "Paused", "closed": "Closed"}
NOTE_LABELS = {"note": "Note", "progress": "Progress", "setback": "Setback"}


class _Page:
    title = ""

    def __init__(self, parent, app):
        self.app, self.ctl, self.theme = app, app.ctl, app.theme
        t = self.theme
        self.frame = t.frame(parent)
        page_header(self, self.title)
        self.scroll = ScrollPage(self.frame, t, max_width=t.s(760))
        self.scroll.outer.pack(fill="both", expand=True)
        self.body = self.scroll.body

    def _card(self, role="background"):
        t = self.theme
        card = t.frame(self.body, role, highlightthickness=1)
        t.paint(card, highlightbackground="border")
        card.pack(fill="x", padx=t.s(24), pady=t.s(4))
        return card

    def _text(self, parent, value, height=4):
        t = self.theme
        box = tk.Text(parent, height=height, wrap="word", relief="flat", highlightthickness=1, bd=0,
                      padx=t.s(8), pady=t.s(6), font=t.fonts["body"], undo=True)
        t.paint(box, bg="background", fg="text", insertbackground="text", highlightbackground="border",
                highlightcolor="focus", selectbackground="accent", selectforeground="background")
        box.insert("1.0", value or "")
        return box

    def _context_checks(self, parent, chosen, role="background"):
        """Checkbuttons for every context; returns a function giving the chosen IDs."""
        t = self.theme
        variables = {}
        row = t.frame(parent, role)
        row.pack(fill="x")
        style = "Panel.TCheckbutton" if role == "panel" else "TCheckbutton"
        for c in self.ctl.contexts():
            v = tk.BooleanVar(value=c["id"] in chosen)
            ttk.Checkbutton(row, text=c["name"], variable=v, style=style).pack(side="left", padx=(0, t.s(10)))
            variables[c["id"]] = v
        return lambda: [cid for cid, v in variables.items() if v.get()]


# ====================================================================== Contexts
class ContextsPage(_Page):
    title = "Contexts"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.selected = None

    def refresh(self, select=None):
        t, body = self.theme, self.body
        clear(body)
        if select:
            self.selected = select
        intro = t.frame(body)
        intro.pack(fill="x", padx=t.s(24), pady=(t.s(16), t.s(4)))
        WrapLabel(intro, style="Muted.TLabel", text=(
            "A context is a short document about one part of your life, such as study, work or family, in your own "
            "words. Select contexts in the composer to use them in a conversation. The reflection side can suggest "
            "additions; you approve each one in the session review.")).pack(fill="x")
        add = t.frame(body)
        add.pack(fill="x", padx=t.s(24), pady=(t.s(8), t.s(8)))
        name = ttk.Entry(add, font=t.fonts["label"])
        name.pack(side="left", fill="x", expand=True)
        name.bind("<Return>", lambda e: self._create(name.get()))
        ttk.Button(add, text="New context", command=lambda: self._create(name.get())).pack(side="left",
                                                                                         padx=(t.s(8), 0))
        contexts = self.ctl.contexts()
        if not contexts:
            WrapLabel(body, text="No contexts yet. Name one above to start.", style="Muted.TLabel").pack(
                fill="x", padx=t.s(24))
        selected_now = set(self.ctl.current.context_ids)
        for c in contexts:
            self._row(c, c["id"] == self.selected, c["id"] in selected_now)

    def _create(self, name):
        try:
            cid = self.ctl.create_context(name)
        except ValueError as e:
            self.app.announce(str(e))
            return
        self.app.announce("Context created")
        self.refresh(select=cid)

    def _row(self, c, expanded, in_session):
        t = self.theme
        role = "panel" if expanded else "background"
        pre = "Panel." if expanded else ""
        card = self._card(role)
        top = t.frame(card, role)
        top.pack(fill="x", padx=t.s(12), pady=t.s(8))
        ttk.Button(top, text=c["name"], style=f"{pre}Link.TButton", command=lambda: self.refresh(select=c["id"])).pack(
            side="left")
        goals = [g for g in self.ctl.goals() if c["id"] in {x["id"] for x in self.ctl.goal_contexts(g["id"])}]
        extra = f"{len(goals)} goal{'s' if len(goals) != 1 else ''}" + (" · in this session" if in_session else "")
        ttk.Label(top, text=extra, style=f"{pre}Muted.TLabel").pack(side="right")
        if not expanded:
            return
        form = t.frame(card, role)
        form.pack(fill="x", padx=t.s(12), pady=(0, t.s(8)))
        ttk.Label(form, text="Name", style="Panel.Muted.TLabel").pack(anchor="w")
        name = ttk.Entry(form, font=t.fonts["label"])
        name.insert(0, c["name"])
        name.pack(fill="x")
        ttk.Label(form, text="What it says", style="Panel.Muted.TLabel").pack(anchor="w", pady=(t.s(8), 0))
        body = self._text(form, c["body"], height=8)
        body.pack(fill="x")
        for g in goals:     # shared records: the same progress shows in every linked context
            WrapLabel(form, style="Panel.Muted.TLabel",
                      text=f"Goal: {g['text']} — {self.ctl.goal_progress(g['id'])['label']}").pack(fill="x", pady=(t.s(4), 0))
        buttons = t.frame(card, role)
        buttons.pack(fill="x", padx=t.s(12), pady=(0, t.s(12)))

        def save():
            try:
                self.ctl.update_context(c["id"], name=name.get(), body=body.get("1.0", "end-1c"),
                                        expected_version=c["version"])
            except ContextConflict:
                messagebox.showinfo("Context changed", "This context was changed since you opened it, for example "
                                    "by an approved suggestion. Your edit was not saved; the latest version is shown "
                                    "now.", parent=self.frame)
                self.refresh()
                return
            except ValueError as e:
                self.app.announce(f"Not saved: {e}")
                return
            self.app.announce("Context saved")
            self.app.conversation.refresh_context_count()
            self.refresh()

        ttk.Button(buttons, text="Save", style="Accent.TButton", command=save).pack(side="left")
        label = "Remove from this session" if in_session else "Use in this session"
        ttk.Button(buttons, text=label, command=lambda: self._toggle(c["id"], in_session)).pack(side="left",
                                                                                              padx=(t.s(8), 0))
        ttk.Button(buttons, text="Delete…", command=lambda: self._delete(c)).pack(side="right")

    def _toggle(self, cid, in_session):
        (self.ctl.unselect_context if in_session else self.ctl.select_context)(cid)
        self.app.conversation.refresh(keep_input=True)
        self.app.refresh_progress()
        self.refresh()

    def _delete(self, c):
        preview = self.ctl.context_deletion_preview(c["id"])
        if preview["blocking"]:
            names = ", ".join(g["text"] for g in preview["blocking"])
            messagebox.showinfo("Context in use", f"These goals only belong to “{c['name']}”: {names}. Link them to "
                                "another context first (Goals → the goal → Contexts).", parent=self.frame)
            return
        linked = len(preview["goals"])
        msg = (f"Delete “{c['name']}”? Its text is removed from this computer. "
               + (f"{linked} goal(s) keep their milestones and notes but lose this link. " if linked else "")
               + "Sessions that used it stop including it. Anything already sent to a remote provider in earlier "
                 "turns stays in that provider's conversation.")
        if messagebox.askyesno("Delete context", msg, parent=self.frame):
            try:
                self.ctl.delete_context(c["id"])
            except ContextInUse as e:
                self.app.announce(str(e))
                return
            self.app.conversation.refresh(keep_input=True)
            self.app.refresh_progress()
            self.refresh()


# ====================================================================== Goals
class GoalsPage(_Page):
    title = "Goals"

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.selected = None

    def refresh(self, select=None):
        t, body = self.theme, self.body
        clear(body)
        goals = self.ctl.goals()
        pinned = self.ctl.pinned_goal()
        if select:
            self.selected = select
        if not goals:
            self.selected = None
            tk.Label(body, image=t.image("empty-goals"), bd=0).pack(pady=(t.s(24), t.s(8)))
            t.paint(body.winfo_children()[-1], bg="background")
            WrapLabel(body, text="No goals yet. A goal is an outcome you want, with milestones you can check off. "
                                 "It belongs to one or more contexts.", style="Muted.TLabel",
                      justify="center").pack(fill="x", padx=t.s(24))
        elif self.selected not in {g["id"] for g in goals}:
            self.selected = pinned["id"] if pinned else goals[0]["id"]
        self._new_goal_form(not goals)
        for g in goals:
            self._goal_row(g, g["id"] == self.selected)
        self._next_step()

    def _new_goal_form(self, primary):
        t = self.theme
        add = t.frame(self.body)
        add.pack(fill="x", padx=t.s(24), pady=(t.s(16), t.s(8)))
        ttk.Label(add, text="Add goal", style="Heading.TLabel").pack(anchor="w")
        if not self.ctl.contexts():
            WrapLabel(add, style="Muted.TLabel", text="Goals belong to a context. Create one in Contexts first."
                      ).pack(fill="x")
            ttk.Button(add, text="Open Contexts", command=lambda: self.app.show_page("contexts")).pack(anchor="w")
            return
        title = ttk.Entry(add, font=t.fonts["label"])
        title.pack(fill="x", pady=(t.s(4), 0))
        ttk.Label(add, text="Intended outcome (optional)", style="Muted.TLabel").pack(anchor="w", pady=(t.s(6), 0))
        outcome = ttk.Entry(add, font=t.fonts["label"])
        outcome.pack(fill="x")
        ttk.Label(add, text="Contexts", style="Muted.TLabel").pack(anchor="w", pady=(t.s(6), 0))
        chosen = self._context_checks(add, set(self.ctl.current.context_ids))
        ttk.Label(add, text="Milestones, one per line (optional; add “ — ” and how you'll know it's done)",
                  style="Muted.TLabel").pack(anchor="w", pady=(t.s(6), 0))
        ms = self._text(add, "", height=3)
        ms.pack(fill="x")

        def save():
            milestones = []
            for line in ms.get("1.0", "end-1c").splitlines():
                head, _, crit = line.partition(" — ")
                if head.strip():
                    milestones.append({"title": head.strip(), "criteria": crit.strip()})
            try:
                gid = self.ctl.add_goal(title.get(), chosen(), outcome=outcome.get(), milestones=milestones)
            except ValueError as e:
                self.app.announce(f"Not added: {e}")
                return
            self.app.announce("Goal added")
            self.app.refresh_progress()
            self.refresh(select=gid)

        ttk.Button(add, text="Add goal", style="Accent.TButton" if primary else "TButton", command=save).pack(
            anchor="w", pady=(t.s(8), 0))

    def _goal_row(self, g, expanded):
        t = self.theme
        role = "panel" if expanded else "background"
        pre = "Panel." if expanded else ""
        card = self._card(role)
        top = t.frame(card, role)
        top.pack(fill="x", padx=t.s(12), pady=t.s(8))
        summary = self.ctl.goal_progress(g["id"])
        ttk.Button(top, text=g["text"], style=f"{pre}Link.TButton",
                   command=lambda: self.refresh(select=g["id"])).pack(side="left", fill="x", expand=True)
        mark = "✓ Pinned · " if g["pinned"] else ""
        ttk.Label(top, text=f"{mark}{summary['label']} · {STATUS_LABELS.get(g['status'], g['status'])}",
                  style=f"{pre}Muted.TLabel").pack(side="right")
        if not expanded:
            return
        box = t.frame(card, role)
        box.pack(fill="x", padx=t.s(12), pady=(0, t.s(8)))
        ttk.Label(box, text="Title", style="Panel.Muted.TLabel").pack(anchor="w")
        title = ttk.Entry(box, font=t.fonts["label"])
        title.insert(0, g["text"])
        title.pack(fill="x")
        ttk.Label(box, text="Intended outcome", style="Panel.Muted.TLabel").pack(anchor="w", pady=(t.s(6), 0))
        outcome = ttk.Entry(box, font=t.fonts["label"])
        outcome.insert(0, g.get("outcome") or "")
        outcome.pack(fill="x")
        row = t.frame(box, role)
        row.pack(fill="x", pady=(t.s(6), 0))
        ttk.Label(row, text="Status", style="Panel.Muted.TLabel").pack(side="left")
        status = ttk.Combobox(row, values=list(STATUS_LABELS.values()), state="readonly", width=10,
                              font=t.fonts["label"])
        status.set(STATUS_LABELS.get(g["status"], "Active"))
        status.pack(side="left", padx=(t.s(8), 0))
        ttk.Label(box, text="Contexts", style="Panel.Muted.TLabel").pack(anchor="w", pady=(t.s(6), 0))
        chosen = self._context_checks(box, {c["id"] for c in self.ctl.goal_contexts(g["id"])}, role="panel")

        def save():
            inv = {v: k for k, v in STATUS_LABELS.items()}
            try:
                self.ctl.update_goal(g["id"], text=title.get(), outcome=outcome.get(), status=inv[status.get()])
                self.ctl.set_goal_contexts(g["id"], chosen())
            except ValueError as e:
                self.app.announce(f"Not saved: {e}")
                return
            self.app.announce("Goal saved")
            self.app.refresh_progress()
            self.refresh()

        ttk.Button(box, text="Save goal", style="Accent.TButton", command=save).pack(anchor="w", pady=(t.s(8), 0))
        self._milestones(card, g, role)
        self._notes(card, g, role)
        buttons = t.frame(card, role)
        buttons.pack(fill="x", padx=t.s(12), pady=(t.s(4), t.s(12)))
        if summary["all_met"]:
            ttk.Button(buttons, text="Complete goal", style="Accent.TButton",
                       command=lambda: self.complete(g)).pack(side="left")
        if not g["pinned"]:
            ttk.Button(buttons, text="Pin as active goal", command=lambda: self._pin(g["id"])).pack(
                side="left", padx=(t.s(8), 0))
        ttk.Button(buttons, text="Delete…", command=lambda: self._delete(g)).pack(side="right")

    def _milestones(self, card, g, role):
        t = self.theme
        box = t.frame(card, role)
        box.pack(fill="x", padx=t.s(12), pady=(t.s(8), 0))
        summary = self.ctl.goal_progress(g["id"])
        ttk.Label(box, text=f"Milestones · {summary['label']}", style="Panel.Heading.TLabel").pack(anchor="w")
        for m in self.ctl.milestones(g["id"]):
            row = t.frame(box, role)
            row.pack(fill="x", pady=(t.s(2), 0))
            met = tk.BooleanVar(value=m["status"] == "met")
            ttk.Checkbutton(row, variable=met, style="Panel.TCheckbutton",
                            command=lambda mid=m["id"], v=met: self._set_met(g, mid, v.get())).pack(side="left")
            label = m["title"] + (f" — done when: {m['criteria']}" if m["criteria"] else "")
            WrapLabel(row, text=label, style="Panel.TLabel").pack(side="left", fill="x", expand=True)
            ttk.Button(row, text="Edit", style="Panel.Link.TButton",
                       command=lambda mm=m: self._edit_milestone(g, mm)).pack(side="right")
            ttk.Button(row, text="Delete", style="Panel.Link.TButton",
                       command=lambda mid=m["id"]: self._delete_milestone(g, mid)).pack(side="right")
        add = t.frame(box, role)
        add.pack(fill="x", pady=(t.s(6), 0))
        title = ttk.Entry(add, font=t.fonts["label"])
        title.pack(side="left", fill="x", expand=True)
        crit = ttk.Entry(add, font=t.fonts["label"], width=24)
        crit.pack(side="left", padx=(t.s(6), 0))

        def add_milestone():
            try:
                self.ctl.add_milestone(g["id"], title.get(), crit.get())
            except ValueError as e:
                self.app.announce(str(e))
                return
            self.app.refresh_progress()
            self.refresh()

        ttk.Button(add, text="Add milestone", command=add_milestone).pack(side="left", padx=(t.s(6), 0))
        WrapLabel(box, text="Left: the milestone. Right: how you'll know it's done.", style="Panel.Muted.TLabel").pack(
            fill="x")

    def _set_met(self, g, mid, met):
        summary = self.ctl.set_milestone_status(mid, "met" if met else "open")
        self.app.refresh_progress()
        if summary["all_met"]:
            self.offer_completion(g["id"])
        self.refresh()

    def offer_completion(self, goal_id):
        g = self.ctl.goal(goal_id)
        if g and g["status"] != "completed" and messagebox.askyesno(
                "All milestones met", f"Every milestone of “{g['text']}” is met. Complete the goal and move it to "
                                      "Achievements?", parent=self.frame):
            self.complete(g)

    def complete(self, g):
        try:
            self.ctl.complete_goal(g["id"])
        except ValueError as e:
            self.app.announce(str(e))
            return
        self.app.announce(f"“{g['text']}” moved to Achievements")
        self.app.refresh_progress()
        if self.app.page_name == "goals":
            self.refresh()

    def _edit_milestone(self, g, m):
        title = simpledialog.askstring("Milestone", "Milestone:", initialvalue=m["title"], parent=self.frame)
        if title is None:
            return
        crit = simpledialog.askstring("Milestone", "How you'll know it's done:", initialvalue=m["criteria"],
                                      parent=self.frame)
        try:
            self.ctl.update_milestone(m["id"], title, crit if crit is not None else m["criteria"])
        except ValueError as e:
            self.app.announce(str(e))
        self.refresh()

    def _delete_milestone(self, g, mid):
        if messagebox.askyesno("Delete milestone", "Delete this milestone?", parent=self.frame):
            self.ctl.delete_milestone(mid)
            self.app.refresh_progress()
            self.refresh()

    def _notes(self, card, g, role):
        t = self.theme
        box = t.frame(card, role)
        box.pack(fill="x", padx=t.s(12), pady=(t.s(10), 0))
        ttk.Label(box, text="Notes", style="Panel.Heading.TLabel").pack(anchor="w")
        row = t.frame(box, role)
        row.pack(fill="x")
        kind = tk.StringVar(value="note")
        for value, label in NOTE_LABELS.items():
            ttk.Radiobutton(row, text=label, value=value, variable=kind, style="Panel.TRadiobutton").pack(
                side="left", padx=(0, t.s(8)))
        when = ttk.Entry(row, width=11, font=t.fonts["label"])
        when.insert(0, date.today().isoformat())
        when.pack(side="right")
        note = ttk.Entry(box, font=t.fonts["label"])
        note.pack(fill="x", pady=(t.s(4), 0))

        def save():
            try:
                self.ctl.record_progress(g["id"], kind.get(), note.get(), when.get().strip())
            except ValueError as e:
                self.app.announce(f"Not saved: {e}")
                return
            self.app.announce("Note saved")
            self.app.refresh_progress()
            self.refresh()

        note.bind("<Return>", lambda e: save())
        ttk.Button(box, text="Add note", command=save).pack(anchor="w", pady=(t.s(4), 0))
        today = date.today()
        for e in self.ctl.progress(g["id"], limit=5):
            line = t.frame(box, role)
            line.pack(fill="x", pady=(t.s(4), 0))
            label = f"{day_label(date.fromisoformat(e['entry_date']), today)} · {NOTE_LABELS.get(e['kind'], e['kind'])}"
            WrapLabel(line, text=f"{label}: {e['note']}", style="Panel.TLabel").pack(side="left", fill="x", expand=True)

    def _pin(self, gid):
        self.ctl.pin_goal(gid)
        self.app.refresh_progress()
        self.refresh(select=gid)

    def _delete(self, g):
        n = len(self.ctl.progress(g["id"]))
        if messagebox.askyesno("Delete goal", f"Delete “{g['text']}”, its milestones and {n} notes? This cannot be "
                                              "undone. (Completing a goal keeps it in Achievements instead.)",
                               parent=self.frame):
            self.ctl.delete_goal(g["id"])
            self.app.refresh_progress()
            self.refresh()

    def _next_step(self):
        t = self.theme
        step = self.ctl.next_step()
        box = t.frame(self.body)
        box.pack(fill="x", padx=t.s(24), pady=(t.s(24), t.s(8)))
        ttk.Label(box, text="Agreed next step", style="Heading.TLabel").pack(anchor="w")
        WrapLabel(box, text="One small step you've agreed with yourself. It shows in the Progress panel and "
                            "can be offered as context.", style="Muted.TLabel").pack(fill="x")
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(6), 0))
        entry = ttk.Entry(row, font=t.fonts["label"])
        if step:
            entry.insert(0, step["text"])
        entry.pack(side="left", fill="x", expand=True)

        def save():
            if not entry.get().strip():
                self.app.announce("Write the next step first")
                return
            current = self.ctl.next_step()
            (self.ctl.edit_memory(current["id"], entry.get()) if current else self.ctl.set_next_step(entry.get()))
            self.app.announce("Next step saved")
            self.app.refresh_progress()

        ttk.Button(row, text="Save next step", command=save).pack(side="left", padx=(t.s(8), 0))
        if step:
            ttk.Button(row, text="Clear", command=lambda: (self.ctl.delete_memory(step["id"]),
                                                           self.app.refresh_progress(), self.refresh())).pack(
                side="left", padx=(t.s(8), 0))


# ====================================================================== Progress
class ProgressPage(_Page):
    """All active goals at a glance: milestone progress and recent notes, shared across contexts."""
    title = "Progress"

    def refresh(self, goal_id=None):
        t, body = self.theme, self.body
        clear(body)
        goals = self.ctl.goals(include_closed=False)
        if not goals:
            tk.Label(body, image=t.image("empty-progress"), bd=0).pack(pady=(t.s(24), t.s(8)))
            t.paint(body.winfo_children()[-1], bg="background")
            WrapLabel(body, text="Add a goal with milestones; progress is counted from the milestones you confirm.",
                      style="Muted.TLabel", justify="center").pack(fill="x", padx=t.s(24))
            ttk.Button(body, text="Go to Goals", style="Accent.TButton",
                       command=lambda: self.app.show_page("goals")).pack(pady=t.s(12))
            return
        today = date.today()
        for g in goals:
            card = self._card("panel" if g["id"] == goal_id else "background")
            role = "panel" if g["id"] == goal_id else "background"
            pre = "Panel." if role == "panel" else ""
            s = self.ctl.goal_progress(g["id"])
            head = t.frame(card, role)
            head.pack(fill="x", padx=t.s(12), pady=(t.s(8), 0))
            ttk.Button(head, text=g["text"], style=f"{pre}Link.TButton",
                       command=lambda gid=g["id"]: self.app.show_page("goals", select=gid)).pack(side="left")
            ttk.Label(head, text=s["label"], style=f"{pre}Muted.TLabel").pack(side="right")
            names = ", ".join(c["name"] for c in self.ctl.goal_contexts(g["id"]))
            WrapLabel(card, text=f"Contexts: {names or '—'}", style=f"{pre}Muted.TLabel").pack(fill="x", padx=t.s(12))
            for m in self.ctl.milestones(g["id"]):
                WrapLabel(card, text=("✓ " if m["status"] == "met" else "○ ") + m["title"],
                          style=f"{pre}TLabel").pack(fill="x", padx=t.s(12))
            for e in self.ctl.progress(g["id"], limit=3):
                WrapLabel(card, style=f"{pre}Muted.TLabel",
                          text=f"{day_label(date.fromisoformat(e['entry_date']), today)} · "
                               f"{NOTE_LABELS.get(e['kind'], e['kind'])}: {e['note']}").pack(fill="x", padx=t.s(12))
            t.frame(card, role, height=t.s(8)).pack()
            if s["all_met"]:
                ttk.Button(card, text="Complete goal…",
                           command=lambda gid=g["id"]: self.app.pages["goals"].offer_completion(gid)).pack(
                    anchor="w", padx=t.s(12), pady=(0, t.s(10)))


# ====================================================================== Achievements
class AchievementsPage(_Page):
    title = "Achievements"

    def refresh(self):
        t, body = self.theme, self.body
        clear(body)
        done = self.ctl.achievements()
        if not done:
            tk.Label(body, image=t.image("goal-milestone"), bd=0).pack(pady=(t.s(24), t.s(8)))
            t.paint(body.winfo_children()[-1], bg="background")
            WrapLabel(body, text="Goals you complete appear here, with their milestones, notes and contexts.",
                      style="Muted.TLabel", justify="center").pack(fill="x", padx=t.s(24))
            return
        for g in done:
            card = self._card()
            when = (g.get("completed_utc") or "")[:10]
            head = t.frame(card)
            head.pack(fill="x", padx=t.s(12), pady=(t.s(8), 0))
            ttk.Label(head, text=g["text"], style="Heading.TLabel").pack(side="left")
            ttk.Label(head, text=f"Completed {when}", style="Muted.TLabel").pack(side="right")
            if g.get("outcome"):
                WrapLabel(card, text=f"Outcome: {g['outcome']}").pack(fill="x", padx=t.s(12))
            names = ", ".join(c["name"] for c in self.ctl.goal_contexts(g["id"]))
            WrapLabel(card, text=f"Contexts: {names or 'none (deleted)'}", style="Muted.TLabel").pack(
                fill="x", padx=t.s(12))
            for m in self.ctl.milestones(g["id"]):
                met = (m.get("met_utc") or "")[:10]
                WrapLabel(card, text=f"✓ {m['title']}" + (f" · {met}" if met else "")).pack(fill="x", padx=t.s(12))
            for e in self.ctl.progress(g["id"]):
                WrapLabel(card, style="Muted.TLabel",
                          text=f"{e['entry_date']} · {NOTE_LABELS.get(e['kind'], e['kind'])}: {e['note']}").pack(
                    fill="x", padx=t.s(12))
            t.frame(card, height=t.s(8)).pack()
