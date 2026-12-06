"""The two side panels: session history (left) and progress (right)."""
import tkinter as tk
from datetime import date
from tkinter import simpledialog, ttk

from app.timefmt import entry_line
from app.ui.widgets import WrapLabel, clear

SESSIONS_WIDTH = 224
PROGRESS_WIDTH = 232


class SessionsPanel:
    def __init__(self, parent, app):
        self.app = app
        self.ctl = app.ctl
        t = self.theme = app.theme
        self.frame = t.frame(parent, "panel", width=t.s(SESSIONS_WIDTH))
        self.frame.pack_propagate(False)
        top = t.frame(self.frame, "panel")
        top.pack(fill="x", padx=t.s(8), pady=(t.s(10), t.s(6)))
        self.new_btn = ttk.Button(top, text="New session", style="Panel.Link.TButton", compound="left",
                                  command=app.new_session)
        t.use_image(self.new_btn, "new-session")
        self.new_btn.pack(side="left", fill="x", expand=True)
        self.hide_btn = ttk.Button(top, style="Panel.Link.TButton", command=lambda: app.hide_panel("sessions"))
        t.use_image(self.hide_btn, "sidebar-toggle")
        self.hide_btn.pack(side="right")
        bottom = t.frame(self.frame, "panel")
        bottom.pack(side="bottom", fill="x", padx=t.s(8), pady=t.s(8))
        t.frame(self.frame, "border", height=1).pack(side="bottom", fill="x")
        self.settings_btn = ttk.Button(bottom, text="Settings", style="Panel.Link.TButton", compound="left",
                                       command=lambda: app.show_page("settings"))
        t.use_image(self.settings_btn, "settings")
        self.settings_btn.pack(fill="x")
        self.tree = ttk.Treeview(self.frame, show="tree", selectmode="browse", takefocus=True)
        self.tree.pack(fill="both", expand=True, padx=(t.s(4), 0))
        self.tree.column("#0", width=t.s(SESSIONS_WIDTH - 16))
        self.tree.bind("<ButtonRelease-1>", self._click)
        self.tree.bind("<Return>", lambda e: self._open_focused())
        self.tree.bind("<Button-3>", self._context_menu)
        self.tree.bind("<Shift-F10>", lambda e: self._context_menu(None))
        self._style_rows()
        t.on_change(self._style_rows)
        self.menu = t.menu(self.tree)
        self.menu.add_command(label="Rename…", command=self._rename)
        self.menu.add_command(label="Delete chat…", command=self._delete)
        self._menu_id = None

    def _style_rows(self):
        f, c = self.theme.fonts, self.theme.c
        self.tree.tag_configure("current", font=f["label_bold"], background=c["background"])
        self.tree.tag_configure("other", font=f["label"], background=c["panel"])
        self.tree.tag_configure("empty", font=f["meta"], foreground=c["muted"], background=c["panel"])

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        current = self.ctl.current.id
        rows = self.ctl.list_sessions()
        if not rows:
            self.tree.insert("", "end", iid="__empty__", text="  No sessions yet", tags=("empty",))
            return
        for s in rows:
            label = s["title"]
            extras = []
            if s["state"] == "draft":
                extras.append("Draft")
            if s["persistence"] == "session_only":
                extras.append("Session only")
            if s["state"] == "ended":
                extras.append("Review")
            if extras:
                label += "  ·  " + ", ".join(extras)
            mark = "✓ " if s["id"] == current else "   "
            self.tree.insert("", "end", iid=s["id"], text=mark + label,
                             tags=("current" if s["id"] == current else "other",))
        if current and self.tree.exists(current):
            self.tree.selection_set(current)
            self.tree.focus(current)
            self.tree.see(current)

    def _click(self, event):
        iid = self.tree.identify_row(event.y)
        if iid and iid != "__empty__":
            self.app.open_session(iid)

    def _open_focused(self):
        iid = self.tree.focus()
        if iid and iid != "__empty__":
            self.app.open_session(iid)

    def _context_menu(self, event):
        iid = self.tree.identify_row(event.y) if event else self.tree.focus()
        if not iid or iid == "__empty__":
            return
        self._menu_id = iid
        if event:
            self.menu.tk_popup(event.x_root, event.y_root)
        else:
            bbox = self.tree.bbox(iid)
            x = self.tree.winfo_rootx() + (bbox[0] if bbox else 0) + 20
            y = self.tree.winfo_rooty() + (bbox[1] if bbox else 0) + 20
            self.menu.tk_popup(x, y)

    def _rename(self):
        sid = self._menu_id
        s = self.ctl.session(sid)
        if not s:
            return
        title = simpledialog.askstring("Rename session", "New title:", initialvalue=s["title"],
                                       parent=self.frame)
        if title and title.strip():
            self.ctl.rename(sid, title)
            self.refresh()
            if sid == self.ctl.current.id:
                self.app.conversation.refresh(keep_input=True)

    def _delete(self):
        self.app.delete_session_dialog(self._menu_id)


class ProgressPanel:
    def __init__(self, parent, app):
        self.app = app
        self.ctl = app.ctl
        t = self.theme = app.theme
        self.frame = t.frame(parent, "panel", width=t.s(PROGRESS_WIDTH))
        self.frame.pack_propagate(False)
        head = t.frame(self.frame, "panel")
        head.pack(fill="x", padx=t.s(14), pady=(t.s(12), t.s(4)))
        ttk.Label(head, text="Progress", style="Panel.Heading.TLabel").pack(side="left")
        self.hide_btn = ttk.Button(head, text="Hide", style="Panel.Link.TButton",
                                   command=lambda: app.hide_panel("progress"))
        self.hide_btn.pack(side="right")
        links = t.frame(self.frame, "panel")
        links.pack(side="bottom", fill="x", padx=t.s(8), pady=t.s(10))
        t.frame(self.frame, "border", height=1).pack(side="bottom", fill="x")
        for label, icon, page in (("Contexts", "privacy", "contexts"), ("Goals", "goals", "goals"),
                                  ("Progress", "progress", "progress"), ("Achievements", "next-step", "achievements"),
                                  ("Session summary", "summary", "summary")):
            b = ttk.Button(links, text=label, style="Panel.Link.TButton", compound="left",
                           command=lambda p=page: app.show_page(p))
            t.use_image(b, icon)
            b.pack(fill="x")
        self.body = t.frame(self.frame, "panel")
        self.body.pack(fill="both", expand=True, padx=t.s(14))

    def refresh(self):
        t = self.theme
        clear(self.body)
        try:
            goals = self.ctl.goals_in_view()
            goal = goals[0] if goals else None
            entries = self.ctl.progress(goal["id"], limit=1) if goal else []
            step = self.ctl.next_step()
            contexts = self.ctl.selected_contexts()
        except Exception:  # a read error gets its own panel, distinct from an empty result
            WrapLabel(self.body, text="Progress unavailable", style="Panel.Heading.TLabel").pack(fill="x",
                                                                                                 pady=t.s(8))
            ttk.Button(self.body, text="Retry", command=self.refresh).pack(anchor="w")
            return
        if not goal:
            tk.Label(self.body, image=t.image("empty-progress"), bd=0).pack(pady=(t.s(12), t.s(8)))
            t.paint(self.body.winfo_children()[-1], bg="panel")
            ttk.Button(self.body, text="Choose a goal", style="Accent.TButton",
                       command=lambda: self.app.show_page("goals")).pack(anchor="w")
            WrapLabel(self.body, text="Approved progress will appear here.", style="Panel.Muted.TLabel").pack(
                fill="x", pady=(t.s(8), 0))
        else:
            if contexts:
                self._section("Contexts", ", ".join(c["name"] for c in contexts))
            title = "Active goal" if len(goals) == 1 else "Active goals"
            ttk.Label(self.body, text=title, style="Panel.Muted.TLabel").pack(anchor="w", pady=(t.s(12), t.s(2)))
            for g in goals[:4]:
                WrapLabel(self.body, text=g["text"], style="Panel.TLabel").pack(fill="x")
                WrapLabel(self.body, text=self.ctl.goal_progress(g["id"])["label"], style="Panel.Muted.TLabel").pack(
                    fill="x", pady=(0, t.s(4)))
            if entries:
                e = entries[0]
                note = ("Setback: " if e["kind"] == "setback" else "") + e["note"]
                self._section("Latest note", entry_line(date.fromisoformat(e["entry_date"]), note,
                                                        date.today()))
        if step:
            self._section("Agreed next step", step["text"], icon="next-step")

    def _section(self, title, text, icon=None):
        t = self.theme
        ttk.Label(self.body, text=title, style="Panel.Muted.TLabel").pack(anchor="w", pady=(t.s(12), t.s(2)))
        WrapLabel(self.body, text=text, style="Panel.TLabel").pack(fill="x")
