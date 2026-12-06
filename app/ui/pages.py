"""Settings, and the header shared by centre pages (planning pages are in planning_pages.py)."""
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk

from app import APP_VERSION, approaches, providers
from app.ui.widgets import ScrollPage, WrapLabel, clear

def page_header(page, title):
    t = page.theme
    head = t.frame(page.frame)
    head.pack(fill="x", padx=t.s(16), pady=(t.s(10), t.s(6)))
    ttk.Button(head, text="← Back to conversation", style="Link.TButton",
               command=page.app.back_to_conversation).pack(side="top", anchor="w")
    ttk.Label(head, text=title, style="Title.TLabel").pack(side="top", anchor="w", pady=(t.s(4), 0))
    t.frame(page.frame, "border", height=1).pack(fill="x")
    return head


class SettingsPage:
    def __init__(self, parent, app):
        self.app, self.ctl, self.theme = app, app.ctl, app.theme
        t = self.theme
        self.frame = t.frame(parent)
        page_header(self, "Settings")
        self.scroll = ScrollPage(self.frame, t, max_width=t.s(760))
        self.scroll.outer.pack(fill="both", expand=True)
        self.body = self.scroll.body

    def _section(self, title, icon=None):
        t = self.theme
        head = t.frame(self.body)
        head.pack(fill="x", padx=t.s(24), pady=(t.s(20), t.s(6)))
        lbl = ttk.Label(head, text=title, style="Heading.TLabel", compound="left")
        if icon:
            t.use_image(lbl, icon)
        lbl.pack(anchor="w")
        box = t.frame(self.body)
        box.pack(fill="x", padx=t.s(24))
        return box

    def refresh(self):
        t, ctl = self.theme, self.ctl
        clear(self.body)

        box = self._section("Appearance")
        theme_var = tk.StringVar(value=ctl.pref("theme"))
        row = t.frame(box)
        row.pack(fill="x")
        for value, label in (("light", "Light"), ("dark", "Dark"), ("system", "Follow system")):
            ttk.Radiobutton(row, text=label, value=value, variable=theme_var,
                            command=lambda: self.app.set_theme(theme_var.get())).pack(side="left",
                                                                                       padx=(0, t.s(12)))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Label(row, text="Text size").pack(side="left")
        sizes = {"90%": 90, "100%": 100, "115%": 115, "130%": 130, "150%": 150}
        size = ttk.Combobox(row, values=list(sizes), state="readonly", width=6, font=t.fonts["label"])
        size.set(f"{ctl.pref('text_scale')}%")
        size.pack(side="left", padx=(t.s(8), 0))
        size.bind("<<ComboboxSelected>>", lambda e: self.app.set_text_scale(sizes[size.get()]))

        self._sessions_section()

        box = self._section("Privacy & storage", "privacy")
        WrapLabel(box, text="Network policy: Local only by default. Local replies come from the model runner on "
                            "this computer (127.0.0.1). Only when you switch a session to Remote-assisted does a "
                            "redacted copy that you review go to the provider chosen under Providers. Saved chats, "
                            "contexts, goals and approved memory are stored in your private app folder: "
                            f"{ctl.data_dir}. Device encryption (BitLocker) is recommended.",
                  style="Muted.TLabel").pack(fill="x")
        storage = tk.StringVar(value=ctl.pref("storage_default"))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Label(row, text="New sessions:").pack(side="left")
        for value, label in (("saved", "Saved on device"), ("session_only", "Session only")):
            ttk.Radiobutton(row, text=label, value=value, variable=storage,
                            command=lambda: ctl.set_pref("storage_default", storage.get())).pack(
                side="left", padx=(t.s(8), 0))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(10), 0))
        ttk.Button(row, text="Export JSON…", command=lambda: self._export("json")).pack(side="left")
        ttk.Button(row, text="Export Markdown…", command=lambda: self._export("md")).pack(side="left",
                                                                                         padx=(t.s(8), 0))
        ttk.Button(row, text="Back up…", command=self._backup).pack(side="left", padx=(t.s(8), 0))
        ttk.Button(row, text="Restore…", command=self._restore).pack(side="left", padx=(t.s(8), 0))
        WrapLabel(box, text="To delete a chat, right-click it in the session list. You'll see the summaries, "
                            "memories and progress that depend on it first.", style="Muted.TLabel").pack(
            fill="x", pady=(t.s(8), 0))

        mems = ctl.memories()
        ttk.Label(box, text=f"Approved memory ({len(mems)})", style="Heading.TLabel").pack(anchor="w",
                                                                                         pady=(t.s(12), 0))
        if not mems:
            WrapLabel(box, text="Nothing yet. Items you approve in a session review appear here.",
                      style="Muted.TLabel").pack(fill="x")
        for m in mems:
            row = t.frame(box)
            row.pack(fill="x", pady=(t.s(4), 0))
            kind = m["kind"].replace("_", " ").capitalize()
            origin = {"user_entry": "written by you", "user_statement": "your statement",
                      "model_inference": "model suggestion you approved"}[m["origin"]]
            WrapLabel(row, text=f"{kind}: {m['text']}  ({origin})").pack(side="left", fill="x", expand=True)
            ttk.Button(row, text="Delete", style="Link.TButton",
                       command=lambda mid=m["id"]: self._delete_memory(mid)).pack(side="right")

        box = self._section("Providers")
        status = {"ready": "Ready", "checking": "Checking…", "unavailable": "Not running (start Ollama)",
                  "model_missing": "Selected model not installed"}[ctl.model_status]
        row = t.frame(box)
        row.pack(fill="x")
        ttk.Label(row, text="Local model").pack(side="left")
        models = ctl.available_models or [ctl.pref("model")]
        pick = ttk.Combobox(row, values=models, state="readonly", width=22, font=t.fonts["label"])
        pick.set(ctl.pref("model"))
        pick.pack(side="left", padx=(t.s(8), 0))
        pick.bind("<<ComboboxSelected>>", lambda e: self.app.set_model(pick.get()))
        ttk.Label(row, text=status, style="Muted.TLabel").pack(side="left", padx=(t.s(8), 0))
        ttk.Button(row, text="Check again", style="Link.TButton", command=self.app.check_model).pack(side="left")
        WrapLabel(box, text="Local replies and redaction use Ollama on this computer. Model downloads are a "
                            "separate step you do in Ollama.", style="Muted.TLabel").pack(fill="x", pady=(t.s(6), 0))
        self._remote_section(box)

        box = self._section("Schedule Maxing", "schedule-connection")
        WrapLabel(box, text="Disconnected. Read-only scheduling context will be offered after the connection "
                            "checks in the feasibility worksheet pass. Reflection works fully without it.",
                  style="Muted.TLabel").pack(fill="x")
        ttk.Label(self.body, text=f"Version {APP_VERSION}", style="Muted.TLabel").pack(anchor="w", padx=t.s(24),
                                                                                       pady=t.s(24))

    def _sessions_section(self):
        t, ctl = self.theme, self.ctl
        box = self._section("Sessions")
        row = t.frame(box)
        row.pack(fill="x")
        ttk.Label(row, text="Default reflection approach").pack(side="left")
        by_label = {a.label: a for a in approaches.APPROACHES}
        pick = ttk.Combobox(row, values=list(by_label), state="readonly", width=28, font=t.fonts["label"])
        pick.set(approaches.resolve(ctl.default_approach()).label)
        pick.pack(side="left", padx=(t.s(8), 0))
        about = WrapLabel(box, style="Muted.TLabel")
        about.pack(fill="x", pady=(t.s(6), 0))

        def describe():
            a = by_label[pick.get()]
            about.configure(text=f"{a.term}. {a.description}")

        def chosen(_event):
            a = by_label[pick.get()]
            ctl.set_default_approach(a.id)
            describe()
            self.app.conversation.refresh(keep_input=True)
            self.app.announce(f"New sessions will start with {a.label}")

        pick.bind("<<ComboboxSelected>>", chosen)
        describe()
        WrapLabel(box, text="Guided reflection approaches shape the kind of questions you're asked. They are not "
                            "therapy, and any exercise stays optional. The default applies to new sessions; to "
                            "change one session, use Session options → Reflection approach.",
                  style="Muted.TLabel").pack(fill="x", pady=(t.s(4), 0))

    def _remote_section(self, box):
        t, ctl = self.theme, self.ctl
        ttk.Label(box, text="Remote-assisted chat", style="Heading.TLabel").pack(anchor="w", pady=(t.s(14), 0))
        WrapLabel(box, style="Muted.TLabel", text=(
            "Optional. When you switch a session to Remote-assisted in the composer, the local model first removes "
            "names and other identifying details, you review the result, and only that copy goes to the provider "
            "chosen here, through its own app on this computer with its tools turned off. Redaction can miss "
            "details. A session keeps its provider once something was sent.")).pack(fill="x")
        choice = tk.StringVar(value=ctl.remote_provider_id())
        status = ctl.provider_status

        def pick():
            ctl.set_remote_provider(choice.get())
            self.app.conversation.refresh(keep_input=True)
            self.refresh()

        ttk.Radiobutton(box, text="None (local only)", value="", variable=choice, command=pick).pack(
            anchor="w", pady=(t.s(6), 0))
        for spec in providers.SPECS:
            av = status.get(spec.id)
            state = "Checking…" if av is None else (f"Available · {av.version}" if av.ok else f"Unavailable: {av.reason}")
            row = t.frame(box)
            row.pack(fill="x")
            rb = ttk.Radiobutton(row, text=spec.label, value=spec.id, variable=choice, command=pick)
            rb.pack(side="left")
            if av is not None and not av.ok and choice.get() != spec.id:
                rb.state(["disabled"])
            ttk.Label(row, text=state, style="Muted.TLabel").pack(side="left", padx=(t.s(8), 0))
        chosen = providers.spec(choice.get())
        if chosen:
            WrapLabel(box, text=chosen.handling, style="Muted.TLabel").pack(fill="x", pady=(t.s(6), 0))
            WrapLabel(box, text=chosen.session_only_note, style="Muted.TLabel").pack(fill="x", pady=(t.s(4), 0))
        ttk.Button(box, text="Check providers again", style="Link.TButton", command=self.app.check_providers).pack(
            anchor="w")

    def _export(self, fmt):
        ext = ".json" if fmt == "json" else ".md"
        if not messagebox.askokcancel("Export", "The export contains your private reflections, goals and "
                                                "approved memory in readable form. Keep it somewhere private.",
                                      parent=self.frame):
            return
        path = filedialog.asksaveasfilename(parent=self.frame, defaultextension=ext,
                                            initialfile=f"reflection-export{ext}",
                                            filetypes=[("Export", f"*{ext}")])
        if path:
            self.ctl.export(path, fmt)
            self.app.announce(f"Exported to {path}")

    def _backup(self):
        path = filedialog.asksaveasfilename(parent=self.frame, defaultextension=".db",
                                            initialfile=f"reflection-backup-{date.today().isoformat()}.db",
                                            filetypes=[("Backup", "*.db")])
        if path:
            self.ctl.backup(path)
            self.app.announce(f"Backup saved to {path}")

    def _restore(self):
        path = filedialog.askopenfilename(parent=self.frame, filetypes=[("Backup", "*.db")])
        if not path:
            return
        staged, problems = self.ctl.stage_restore(path)
        if problems:
            messagebox.showerror("Restore", "This backup can't be restored:\n\n" + "\n".join(problems),
                                 parent=self.frame)
            return
        if messagebox.askyesno("Restore", "The backup passed its checks. Replace all saved chats, goals and "
                                          "memory on this device with it? Current saved data will be lost.",
                               parent=self.frame):
            self.ctl.apply_restore(staged)
            self.app.after_restore()
        else:
            import os
            os.remove(staged)

    def _delete_memory(self, mid):
        if messagebox.askyesno("Delete memory", "Delete this approved memory? It will no longer be offered as "
                                                "context.", parent=self.frame):
            self.ctl.delete_memory(mid)
            self.app.refresh_progress()
            self.refresh()
