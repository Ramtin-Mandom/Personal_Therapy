"""The conversation page: header, transcript, help card and composer."""
import tkinter as tk
from tkinter import ttk

from app import approaches, providers, safety, yapping
from app.domain import Depth, Feeling
from app.ui import remote_preview
from app.ui.layout import composer_lines
from app.ui.widgets import Tooltip, WrapLabel

MAX_COLUMN = 720
STORAGE_LABELS = {"saved": "Saved on device", "session_only": "Session only"}
MODE_LABELS = {"formal": "Formal", "yapping": "Yapping"}
STATUS_TEXT = {"unavailable": "Local model unavailable. You can still write without a reply.",
               "model_missing": "The selected local model is not installed. Choose one in Settings.",
               "checking": "Checking the local model…", "ready": ""}


class ConversationPage:
    def __init__(self, parent, app):
        self.app = app
        self.ctl = app.ctl
        t = self.theme = app.theme
        self.frame = t.frame(parent)
        self._draft_job = None
        self._turn_buttons = []
        self._follow = True
        self._source_turn = None

        # ---------------------------------------------------------------- header
        self.header = t.frame(self.frame)
        self.header.pack(fill="x", padx=t.s(16), pady=(t.s(10), t.s(6)))
        left = t.frame(self.header)
        left.pack(side="left", fill="x", expand=True)
        self.sessions_btn = ttk.Button(left, text="Sessions", style="Link.TButton",
                                       command=lambda: app.toggle_panel("sessions", self.sessions_btn))
        t.use_image(self.sessions_btn, "session-history")
        self.sessions_btn.configure(compound="left")
        self.title_lbl = ttk.Label(left, style="Title.TLabel")
        self.title_lbl.pack(side="top", anchor="w")
        self.storage_lbl = ttk.Label(left, style="Muted.TLabel")
        self.storage_lbl.pack(side="top", anchor="w")
        right = t.frame(self.header)
        right.pack(side="right", anchor="n")
        self.progress_btn = ttk.Button(right, text="Progress", style="Link.TButton",
                                       command=lambda: app.toggle_panel("progress", self.progress_btn))
        t.use_image(self.progress_btn, "progress")
        self.progress_btn.configure(compound="left")
        self.options_btn = ttk.Menubutton(right, text="Session options", style="Menubutton.TMenubutton")
        self.options_menu = t.menu(self.options_btn)
        self.options_btn.configure(menu=self.options_menu)
        self.options_btn.pack(side="left", padx=(t.s(8), 0))
        self.end_btn = ttk.Button(right, text="End session", command=self.end_session)
        self.end_btn.pack(side="left", padx=(t.s(8), 0))
        self.depth_var = tk.StringVar(value=Depth.STANDARD.value)
        self.approach_var = tk.StringVar(value=approaches.DEFAULT_ID)
        self.approach_menu = t.menu(self.options_menu)
        self.feeling_var = tk.StringVar(value="")
        self._build_options_menu()
        sep = t.frame(self.frame, "border", height=1)
        sep.pack(fill="x")

        # ---------------------------------------------------------------- composer (packed first: anchored)
        self.bottom = t.frame(self.frame)
        self.bottom.pack(side="bottom", fill="x")
        t.frame(self.bottom, "border", height=1).pack(fill="x")
        self.composer_col = t.frame(self.bottom)
        self.composer_col.pack(fill="x", pady=(t.s(8), t.s(10)))

        self.ended_bar = t.frame(self.composer_col, "panel")
        self.ended_lbl = WrapLabel(self.ended_bar, style="Panel.TLabel", text="")
        self.ended_lbl.pack(side="left", fill="x", expand=True, padx=t.s(12), pady=t.s(10))
        self.continue_btn = ttk.Button(self.ended_bar, text="Continue session", style="Accent.TButton",
                                       command=self.continue_session)
        self.summary_btn = ttk.Button(self.ended_bar, text="Open session summary",
                                      command=lambda: app.show_page("summary"))
        self.summary_btn.pack(side="right", padx=t.s(12), pady=t.s(8))

        self.storage_row = t.frame(self.composer_col)
        ttk.Label(self.storage_row, text="Storage:", style="Muted.TLabel").pack(side="left")
        self.storage_var = tk.StringVar(value="saved")
        for value, label in STORAGE_LABELS.items():
            ttk.Radiobutton(self.storage_row, text=label, value=value, variable=self.storage_var,
                            command=self._storage_changed).pack(side="left", padx=(t.s(8), 0))
        # Mode: formal (reflection) or yapping (topics for fun, nothing written at the end). Fixed once written.
        ttk.Label(self.storage_row, text="Mode:", style="Muted.TLabel").pack(side="left", padx=(t.s(16), 0))
        self.mode_var = tk.StringVar(value="formal")
        for value, label in MODE_LABELS.items():
            ttk.Radiobutton(self.storage_row, text=label, value=value, variable=self.mode_var,
                            command=self._mode_changed).pack(side="left", padx=(t.s(8), 0))
        self.style_var = tk.StringVar(value=yapping.DEFAULT_STYLE)
        self.setup_lbl = ttk.Label(self.storage_row, style="Muted.TLabel")
        self.setup_lbl.pack(side="right")

        self.ctx_row = t.frame(self.composer_col)
        self.ctx_row.pack(fill="x")
        self.ctx_btn = ttk.Menubutton(self.ctx_row, text="Context (0)", style="Menubutton.TMenubutton")
        self.ctx_menu = t.menu(self.ctx_btn)
        self.ctx_menu.configure(postcommand=self._fill_context_menu)
        self.ctx_btn.configure(menu=self.ctx_menu)
        self.ctx_btn.pack(side="left")
        self._menu_vars = []
        self.route_var = tk.StringVar(value="local")
        self.route_btn = ttk.Menubutton(self.ctx_row, text="Local only", style="Menubutton.TMenubutton")
        self.route_menu = t.menu(self.route_btn)
        self.route_menu.configure(postcommand=self._fill_route_menu)
        self.route_btn.configure(menu=self.route_menu)
        self.route_btn.pack(side="right")
        self.tags = t.frame(self.ctx_row)
        self.tags.pack(side="left", fill="x", expand=True, padx=(t.s(6), t.s(6)))

        # Dictation bar: shown only while recording or transcribing, above the input it writes into.
        self.dictation_bar = t.frame(self.composer_col, "panel")
        self.dictation_lbl = ttk.Label(self.dictation_bar, style="Panel.TLabel")
        self.dictation_lbl.pack(side="left", padx=t.s(10), pady=t.s(6))
        ttk.Button(self.dictation_bar, text="Cancel", style="Panel.Link.TButton",
                   command=self.cancel_dictation).pack(side="right", padx=t.s(6))
        self._dictation_job = None
        self._dictation_id = None

        self.input = tk.Text(self.composer_col, height=2, wrap="word", undo=True, relief="flat",
                             highlightthickness=1, bd=0, padx=t.s(10), pady=t.s(8), font=t.fonts["body"])
        t.paint(self.input, bg="background", fg="text", insertbackground="text", highlightbackground="border",
                highlightcolor="focus", selectbackground="accent", selectforeground="background")
        self.input.pack(fill="x", pady=(t.s(6), t.s(6)))
        self.input.bind("<<Modified>>", self._on_modified)
        # Enter sends; Shift+Enter or Ctrl+Shift+Enter starts a new line (the more specific binding wins).
        for key in ("<Return>", "<KP_Enter>", "<Control-Return>", "<Control-KP_Enter>"):
            self.input.bind(key, self._enter_send)
        for key in ("<Shift-Return>", "<Shift-KP_Enter>", "<Control-Shift-Return>", "<Control-Shift-KP_Enter>"):
            self.input.bind(key, self._new_line)
        self.input.bind("<Tab>", self._focus_next)
        self.input.bind("<Shift-Tab>", self._focus_prev)

        actions = t.frame(self.composer_col)
        actions.pack(fill="x")
        self.feeling_btn = ttk.Menubutton(actions, style="Menubutton.TMenubutton", compound="left")
        self.feeling_menu = t.menu(self.feeling_btn)
        self.feeling_btn.configure(menu=self.feeling_menu)
        self.feeling_btn.pack(side="left")
        self._build_feeling_menu()
        self.help_btn = ttk.Button(actions, text="Help", style="Link.TButton", command=self.toggle_help)
        self.help_btn.pack(side="right", padx=(t.s(8), 0))
        self.send_btn = ttk.Button(actions, text="Send", style="Accent.TButton", compound="left",
                                   command=self.send_or_stop)
        t.use_image(self.send_btn, "send-onaccent")
        self.send_btn.pack(side="right")
        self.journal_btn = ttk.Button(actions, text="Write without a reply", command=self.write_journal)
        self.journal_btn.pack(side="right", padx=(0, t.s(8)))
        # An icon-only button; its text stays the accessible name and shows as a tooltip.
        self.mic_btn = ttk.Button(actions, text="Dictate", compound="image", command=self.toggle_dictation)
        t.use_image(self.mic_btn, "mic")
        self.mic_btn.pack(side="right", padx=(0, t.s(8)))
        Tooltip(self.mic_btn)
        self.status_lbl = WrapLabel(self.composer_col, style="Muted.TLabel")
        self.status_lbl.pack(fill="x", pady=(t.s(6), 0))

        # ---------------------------------------------------------------- transcript
        self.middle = t.frame(self.frame)
        self.middle.pack(side="top", fill="both", expand=True)
        self.text = tk.Text(self.middle, wrap="word", relief="flat", bd=0, highlightthickness=0, cursor="arrow",
                            padx=t.s(24), pady=t.s(12), font=t.fonts["body"], spacing2=t.s(4), takefocus=True)
        t.paint(self.text, bg="background", fg="text", selectbackground="accent", selectforeground="background",
                inactiveselectbackground="paper")
        self.scroll = ttk.Scrollbar(self.middle, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=self._on_text_scroll)
        self.scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<Configure>", self._on_text_resize)
        self.text.bind("<Key>", self._readonly_key)
        self.jump_btn = ttk.Button(self.middle, text="Jump to latest ↓", command=self.jump_latest)
        self._style_text()
        t.on_change(self._style_text)

        self.help_card = t.frame(self.middle, "panel", highlightthickness=2)
        t.paint(self.help_card, highlightbackground="accent", highlightcolor="accent")
        ttk.Label(self.help_card, text=safety.HELP_TITLE, style="Panel.Heading.TLabel").pack(
            anchor="w", padx=t.s(16), pady=(t.s(14), t.s(6)))
        WrapLabel(self.help_card, text=safety.HELP_TEXT, style="Panel.TLabel").pack(
            fill="x", padx=t.s(16))
        ttk.Button(self.help_card, text="Close help", command=self.hide_help).pack(
            anchor="e", padx=t.s(16), pady=t.s(12))
        self._help_opener = None

        self.welcome = None
        self.bottom.bind("<Configure>", self._center_composer)

    # ================================================================ building blocks
    def _style_text(self):
        t, f, c = self.theme, self.theme.fonts, self.theme.c
        self.text.tag_configure("speaker", font=f["speaker"], foreground=c["muted"], spacing1=t.s(24),
                                spacing3=t.s(4))
        self.text.tag_configure("you", background=c["panel"], lmargin1=t.s(12), lmargin2=t.s(12),
                                rmargin=t.s(12), spacing1=t.s(8), spacing3=t.s(8), font=f["body"])
        self.text.tag_configure("reply", font=f["body"], foreground=c["text"])
        self.text.tag_configure("journal", font=f["body"], foreground=c["text"], lmargin1=t.s(12),
                                lmargin2=t.s(12))
        self.text.tag_configure("status", font=f["meta"], foreground=c["muted"], spacing1=t.s(4))
        self.text.tag_configure("intro", font=f["label"], foreground=c["muted"], justify="center")
        self.text.tag_configure("intro_title", font=f["title"], foreground=c["text"], justify="center",
                                spacing1=t.s(8), spacing3=t.s(8))
        self.text.tag_configure("center", justify="center")
        self.text.tag_configure("source", background=c["paper"])
        self.text.tag_raise("source")
        self.text.tag_raise("sel")

    def _build_options_menu(self):
        m = self.options_menu
        m.delete(0, "end")
        m.add_command(label="Depth", state="disabled")
        for d in Depth:
            m.add_radiobutton(label=d.label, value=d.value, variable=self.depth_var,
                              command=lambda: self._settings_changed(depth=Depth(self.depth_var.get())))
        m.add_separator()
        yap = self.ctl.current.mode == "yapping"
        if yap:
            m.add_command(label="Yapping style · for your next message", state="disabled")
            for s in yapping.STYLES:
                m.add_radiobutton(label=s.label, accelerator=s.description, value=s.id, variable=self.style_var,
                                  command=lambda: self._settings_changed(style=self.style_var.get()))
        else:
            current = approaches.resolve(self.approach_var.get())
            m.add_cascade(label=f"Reflection approach: {current.label}", menu=self.approach_menu)
            am = self.approach_menu
            am.delete(0, "end")
            am.add_command(label="Guided reflection approaches · for your next message", state="disabled")
            for a in approaches.APPROACHES:
                am.add_radiobutton(label=a.label, accelerator=a.term, value=a.id, variable=self.approach_var,
                                   command=lambda: self._settings_changed(approach=self.approach_var.get()))
        if self.app.progress_undocked():
            m.add_separator()
            m.add_command(label="Close session" if yap else "End session", command=self.end_session)

    def _build_feeling_menu(self):
        m = self.feeling_menu
        m.delete(0, "end")
        for f in Feeling:
            m.add_radiobutton(label=f.label, value=f.value, variable=self.feeling_var, compound="left",
                              image=self.theme.image(f.value),
                              command=lambda: self._settings_changed(feeling=Feeling(self.feeling_var.get())))

    def _fill_context_menu(self):
        m = self.ctx_menu
        m.delete(0, "end")
        self._menu_vars = []
        m.add_command(label="Contexts for this session", state="disabled")
        selected = set(self.ctl.current.context_ids)
        for c in self.ctl.contexts():
            var = tk.BooleanVar(value=c["id"] in selected)
            self._menu_vars.append(var)
            m.add_checkbutton(label=c["name"], variable=var,
                              command=lambda cid=c["id"], v=var: self._toggle_context(cid, v.get()))
        m.add_command(label="New context…", command=self._new_context)
        m.add_command(label="Manage contexts…", command=lambda: self.app.show_page("contexts"))
        m.add_separator()
        goals = self.ctl.goals_in_view()
        m.add_command(label="Goals in context: " + (", ".join(g["text"] for g in goals[:3]) or "none")
                      + (f" and {len(goals) - 3} more" if len(goals) > 3 else ""), state="disabled")

    def _toggle_context(self, cid, on):
        (self.ctl.select_context if on else self.ctl.unselect_context)(cid)
        self.refresh_context_count()
        self.app.refresh_progress()
        name = (self.ctl.context(cid) or {}).get("name", "Context")
        self.app.announce(f"{name} {'added to' if on else 'removed from'} this session")

    def _new_context(self):
        from tkinter import simpledialog
        name = simpledialog.askstring("New context", "Name (for example Study, Work, Family):", parent=self.frame)
        if not name:
            return
        try:
            cid = self.ctl.create_context(name, select=True)
        except ValueError as e:
            self.app.announce(str(e))
            return
        self.refresh_context_count()
        self.app.refresh_progress()
        self.app.announce("Context created and added. Describe it under Manage contexts.")
        self.app.pages["contexts"].selected = cid

    def _render_tags(self):
        t = self.theme
        for w in self.tags.winfo_children():
            w.destroy()
        chosen = self.ctl.selected_contexts()
        for c in chosen[:4]:
            ttk.Button(self.tags, text=f"{c['name']}  ✕", style="Link.TButton",
                       command=lambda cid=c["id"]: self._toggle_context(cid, False)).pack(side="left")
        if len(chosen) > 4:
            ttk.Label(self.tags, text=f"+{len(chosen) - 4} more", style="Muted.TLabel").pack(side="left")

    # ---------------------------------------------------------------- processing mode
    def _route_label(self):
        if self.ctl.current.route != "remote":
            return "Local only"
        spec = providers.spec(self.ctl.session_provider_id())
        return f"Remote-assisted · {spec.label.split(' · ')[0]}" if spec else "Remote-assisted"

    def _fill_route_menu(self):
        m = self.route_menu
        m.delete(0, "end")
        self.route_var.set(self.ctl.current.route)
        m.add_radiobutton(label="Local only: replies from the model on this computer", value="local",
                          variable=self.route_var, command=lambda: self._set_route("local"))
        spec = providers.spec(self.ctl.session_provider_id())
        reason = self.ctl.remote_block_reason()
        label = f"Remote-assisted: a request you review goes to {spec.label}" if spec else \
            "Remote-assisted (choose a provider in Settings)"
        m.add_radiobutton(label=label, value="remote", variable=self.route_var, command=lambda: self._set_route("remote"),
                          state="disabled" if reason else "normal")
        if reason:
            m.add_command(label=reason if len(reason) < 110 else reason[:107] + "…", state="disabled")
        m.add_separator()
        last = self.ctl.last_outbound()
        m.add_command(label="Show what was sent last…", state="normal" if last else "disabled",
                      command=lambda: remote_preview.show_sent(self.app, self.ctl.last_outbound()))
        m.add_command(label="Provider settings…", command=lambda: self.app.show_page("settings"))

    def _set_route(self, route):
        try:
            self.ctl.set_route(route)
        except ValueError as e:
            self.route_var.set(self.ctl.current.route)
            self.app.announce(str(e))
            return
        self.route_btn.configure(text=self._route_label())
        if not self.ctl.turns():
            self.render_transcript()
        self.app.announce("Remote-assisted: you'll review the request before anything is sent"
                          if route == "remote" else "Local only: nothing leaves this computer")

    # ================================================================ refresh
    def refresh(self, keep_input=False):
        """Rebuilds the page for the controller's current session."""
        if self.ctl.dictation_state() is None and self._dictation_id is not None:
            self._dictation_id = None
        self._show_dictation()
        ctl, cur = self.ctl, self.ctl.current
        s = ctl.session()
        self.title_lbl.configure(text=s["title"] if s else "New session")
        storage = STORAGE_LABELS[cur.persistence]
        if s and s["state"] == "draft":
            storage += " · Draft"
        if cur.mode == "yapping":
            storage += f" · Yapping: {yapping.resolve(cur.settings.style).label}"
        self.storage_lbl.configure(text=storage)
        self.storage_var.set(cur.persistence)
        self.mode_var.set(cur.mode)
        yap = cur.mode == "yapping"
        self.style_var.set(cur.settings.style or yapping.DEFAULT_STYLE)
        self.depth_var.set(cur.settings.depth.value)
        self.approach_var.set(cur.settings.approach)
        self.feeling_var.set(cur.settings.feeling.value if cur.settings.feeling else "")
        self._update_feeling_button()
        self._build_options_menu()
        ended = bool(s and s["state"] in ("ended", "reviewed"))
        if ended:
            self.ctx_row.pack_forget()
            self.input.pack_forget()
            self.storage_row.pack_forget()
            self.feeling_btn.master.pack_forget()
            self.ended_bar.pack(fill="x", before=self.status_lbl)
            if s["state"] == "reviewed" and yap:
                self.ended_lbl.configure(text="This yapping session is closed. Nothing was written to your "
                                              "contexts or goals. Continue it to keep talking.")
                self.summary_btn.pack_forget()
                self.continue_btn.pack(side="right", pady=self.theme.s(8))
            elif s["state"] == "reviewed":
                self.summary_btn.pack(side="right", padx=self.theme.s(12), pady=self.theme.s(8))
                self.ended_lbl.configure(text="This session is saved. Continue it to keep talking; what was "
                                              "saved stays saved.")
                self.continue_btn.pack(side="right", pady=self.theme.s(8))
            else:
                self.ended_lbl.configure(text="This session has ended and is being saved. The transcript is "
                                              "read-only until then.")
                self.continue_btn.pack_forget()
        else:
            self.ended_bar.pack_forget()
            self.ctx_row.pack(fill="x", before=self.status_lbl)
            self.input.pack(fill="x", pady=(self.theme.s(6), self.theme.s(6)), after=self.ctx_row)
            self.feeling_btn.master.pack(fill="x", after=self.input)
            if yap:
                self.feeling_btn.pack_forget()                # yapping needs no feeling
            elif not self.feeling_btn.winfo_manager():
                self.feeling_btn.pack(side="left")
            if cur.id is None:
                self.storage_row.pack(fill="x", before=self.ctx_row, pady=(0, self.theme.s(6)))
                self.setup_lbl.configure(text=self._setup_text())
            else:
                self.storage_row.pack_forget()
        self.end_btn.configure(text="Close session" if yap else "End session",
                               state="normal" if s and s["state"] == "open" else "disabled")
        self.frame.after_idle(self._build_options_menu)   # the mode decides between approaches and styles
        if not keep_input:
            self._set_input(s["draft_text"] if s and not ended else "")
        self.render_transcript()
        self.refresh_context_count()
        self.refresh_status()

    def _update_feeling_button(self):
        f = self.ctl.current.settings.feeling
        if f is None:
            self.feeling_btn.configure(text="How are you feeling?", image="")
        else:
            self.feeling_btn.configure(text=f"Feeling: {f.label}", image=self.theme.image(f.value))

    def refresh_context_count(self):
        n = len(self.ctl.selected_contexts())
        self.ctx_btn.configure(text=f"Context ({n})")
        self._render_tags()
        self.route_btn.configure(text=self._route_label())

    def refresh_status(self):
        pending = self.ctl.pending is not None and self.ctl.pending[0] == self.ctl.current.id
        preparing = self.ctl.preparing is not None
        if pending or preparing:
            self.send_btn.configure(text="Stop", style="TButton")
            self.theme.use_image(self.send_btn, "stop")
            if preparing:
                text = "Reading your message on this computer…"
            elif self.ctl.turns() and self.ctl.turns()[-1]["route"] == "remote":
                text = f"Waiting for {self._route_label().split(' · ')[-1]}…"
            else:
                text = "Preparing reply…"
            self.status_lbl.configure(text=text)
        else:
            self.send_btn.configure(text="Send", style="Accent.TButton")
            self.theme.use_image(self.send_btn, "send-onaccent")
            self.status_lbl.configure(text=STATUS_TEXT.get(self.ctl.model_status, ""))
        busy_elsewhere = self.ctl.pending is not None and not pending and not preparing
        self.send_btn.state(["disabled"] if busy_elsewhere else ["!disabled"])

    def update_header_buttons(self, sessions_mode, progress_mode):
        if sessions_mode == "docked":
            self.sessions_btn.pack_forget()
        else:
            self.sessions_btn.pack(side="top", anchor="w", before=self.title_lbl)
        if progress_mode == "docked":
            self.progress_btn.pack_forget()
            self.end_btn.pack(side="left", padx=(self.theme.s(8), 0))
        else:
            self.progress_btn.pack(side="left", before=self.options_btn)
            self.end_btn.pack_forget()
        self._build_options_menu()

    # ================================================================ transcript
    def render_transcript(self):
        txt = self.text
        at_bottom = self._at_bottom()
        old_view = txt.yview()[0]
        for b in self._turn_buttons:
            b.destroy()
        self._turn_buttons = []
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        turns = self.ctl.turns()
        if not turns:
            self._render_welcome()
        pending_tid = self.ctl.pending[1] if self.ctl.pending and self.ctl.pending[0] == self.ctl.current.id \
            else None
        proposals_by_turn = {}
        for p in self.ctl.chat_proposals(statuses=("pending", "accepted")):
            if p["status"] == "pending" or p["kind"] == "dot_message":     # a sent message for Dot stays shown
                proposals_by_turn.setdefault(p["turn_id"], []).append(p)
        for t in turns:
            txt.mark_set(f"turn-{t['id']}", "end-1c")
            txt.mark_gravity(f"turn-{t['id']}", "left")
            remote = t["route"] == "remote"
            if t["role"] == "user":
                txt.insert("end", "You · remote-assisted\n" if remote else "You\n", "speaker")
                txt.insert("end", t["text"] + "\n", ("you", f"t-{t['id']}"))
                if t["id"] == pending_tid:
                    txt.insert("end", "Preparing reply…\n", "status")
                elif t["delivery"] in ("unanswered", "stopped"):
                    unknown = remote and t["remote_state"] == "unknown"
                    label = "Reply unavailable" if t["delivery"] == "unanswered" else "Stopped"
                    if unknown:
                        label += " · the provider may have received it; Retry asks for one answer"
                    txt.insert("end", label + "   ", "status")
                    self._turn_button("Retry", lambda tid=t["id"]: self.retry(tid))
                    if not unknown:
                        txt.insert("end", " ", "status")
                        self._turn_button("Edit message", lambda tid=t["id"]: self.edit_failed(tid))
                    txt.insert("end", "\n", "status")
                if remote:
                    self._turn_button("What was sent", lambda tid=t["id"]: remote_preview.show_sent(
                        self.app, self.ctl.outbound_for(tid)))
                    txt.insert("end", "\n", "status")
                for p in proposals_by_turn.get(t["id"], []):      # the user's own requests, right under them
                    self._proposal_card(p)
            elif t["role"] == "assistant":
                txt.insert("end", "Reflection · remote-assisted\n" if remote else "Reflection\n", "speaker")
                txt.insert("end", t["text"] + "\n", ("reply", f"t-{t['id']}"))
                for p in proposals_by_turn.get(t["id"], []):
                    self._proposal_card(p)
            else:
                txt.insert("end", "Journal\n", "speaker")
                txt.insert("end", t["text"] + "\n", ("journal", f"t-{t['id']}"))
        if self._source_turn:
            ranges = txt.tag_ranges(f"t-{self._source_turn}")
            if ranges:
                txt.tag_add("source", ranges[0], ranges[1])
        txt.configure(state="disabled")
        if self._source_turn:
            txt.see(f"turn-{self._source_turn}")
        elif at_bottom or self._follow:
            txt.see("end")
            self.jump_btn.place_forget()
        else:
            txt.yview_moveto(old_view)
            self.jump_btn.place(relx=1.0, rely=1.0, x=-self.theme.s(28), y=-self.theme.s(12), anchor="se")
        self._follow = False

    def _render_welcome(self):
        txt = self.text
        txt.insert("end", "\n")
        start = txt.index("end-1c")
        txt.image_create("end", image=self.theme.image("welcome-chat"))
        txt.tag_add("center", start, "end")
        if self.ctl.current.mode == "yapping":
            txt.insert("end", "\nWhat shall we talk about?\n", "intro_title")
            style = yapping.resolve(self.ctl.current.settings.style)
            where = (f"You review each request, then it goes to {self._route_label().split(' · ')[-1]}."
                     if self.ctl.current.route == "remote" else "Replies come from the model on this computer; "
                     "switch to Remote-assisted below for a stronger model.")
            txt.insert("end", "Yapping: pick any educational, political or historical topic and talk it through "
                              f"for fun. Style: {style.label}. {style.description} Change it under Session "
                              f"options. Add a context if you want background. {where} Closing the session "
                              "writes nothing to your contexts or goals.\n", "intro")
            return
        txt.insert("end", "\nHow are you feeling?\n", "intro_title")
        if self.ctl.model_status in ("unavailable", "model_missing"):
            intro = ("Choose a feeling below, then write. The local model is not available right now, "
                     "so you can write without a reply and come back later.")
        elif self.ctl.current.route == "remote":
            intro = ("Choose a feeling below and write whatever is on your mind. Remote-assisted: you review the "
                     f"request, then it is sent to {self._route_label().split(' · ')[-1]} as you wrote it. Ask for "
                     "something to go to Dot or to change a goal, and the answer brings that too.")
        else:
            intro = ("Choose a feeling below and write whatever is on your mind. Replies are made by a model "
                     "on this computer. Nothing leaves your device.")
        txt.insert("end", intro + "\n", "intro")

    def _proposal_card(self, p):
        """A suggestion from the reply, embedded in the transcript with its own decision buttons."""
        t = self.theme
        info = self.ctl.describe_proposal(p)
        width = max(t.s(320), min(self.text.winfo_width() - 2 * int(self.text.cget("padx")) - t.s(8), t.s(700)))
        card = t.frame(self.text, "panel", highlightthickness=1, width=width)
        t.paint(card, highlightbackground="border")
        pid, kind = p["id"], p["kind"]
        requested = p["payload"].get("reason") == "You asked for this."
        prefix = {"notice": "", "choose": ""}.get(kind, "Your request · " if requested else "Suggestion · ")
        ttk.Label(card, text=prefix + info["title"], style="Panel.Heading.TLabel",
                  wraplength=width - t.s(24)).pack(anchor="w", padx=t.s(12), pady=(t.s(8), t.s(2)))
        if info["detail"]:
            ttk.Label(card, text=info["detail"], style="Panel.TLabel", wraplength=width - t.s(24),
                      justify="left").pack(anchor="w", padx=t.s(12))
        if p["payload"].get("reason") and not requested:
            ttk.Label(card, text="Why: " + p["payload"]["reason"], style="Panel.Muted.TLabel",
                      wraplength=width - t.s(24), justify="left").pack(anchor="w", padx=t.s(12))
        row = t.frame(card, "panel")
        if kind == "dot_message":
            self._dot_status(card, p, width)
        row.pack(fill="x", padx=t.s(12), pady=t.s(8))
        if kind == "dot_message":
            self._dot_buttons(row, p)
        elif kind in ("notice", "choose", "goal_status", "goal_complete", "goal_delete"):
            self._request_buttons(row, p, info)
        elif kind == "context_update":
            add = ttk.Button(row, text="Add to context", style="Accent.TButton", command=lambda: self._accept(pid))
            add.pack(side="left")
            if info["stale"]:
                add.state(["disabled"])
        elif kind == "goal_new":
            ttk.Button(row, text="Accept", style="Accent.TButton", command=lambda: self._accept(pid)).pack(side="left")
            ttk.Button(row, text="Adjust…", command=lambda: self._adjust_goal(p)).pack(side="left", padx=(t.s(6), 0))
        elif kind == "goal_update":
            accept = ttk.Button(row, text="Accept change", style="Accent.TButton", command=lambda: self._accept(pid))
            accept.pack(side="left")
            adjust = ttk.Button(row, text="Adjust…", command=lambda: self._adjust_goal_change(p))
            adjust.pack(side="left", padx=(t.s(6), 0))
            if info["stale"]:
                accept.state(["disabled"])
                if self.ctl.goal(p["payload"]["goal_id"]) is None or \
                        self.ctl.goal(p["payload"]["goal_id"])["status"] == "completed":
                    adjust.state(["disabled"])
        elif kind == "milestone_status":
            label = "Confirm" if p["payload"]["status"] == "met" else "Mark not done"
            confirm = ttk.Button(row, text=label, style="Accent.TButton", command=lambda: self._accept(pid))
            confirm.pack(side="left")
            if info["stale"]:
                confirm.state(["disabled"])
        else:
            ttk.Button(row, text="Save note", style="Accent.TButton", command=lambda: self._accept(pid)).pack(side="left")
            ttk.Button(row, text="Edit…", command=lambda: self._edit_note(p)).pack(side="left", padx=(t.s(6), 0))
        if kind not in ("notice", "choose", "dot_message"):
            dismiss = "Not yet" if kind == "milestone_status" and p["payload"]["status"] == "met" else (
                "Cancel" if requested else "Dismiss")
            ttk.Button(row, text=dismiss, command=lambda: self._dismiss(pid)).pack(side="left", padx=(t.s(6), 0))
        self.text.window_create("end", window=card, padx=0, pady=t.s(4))
        self.text.insert("end", "\n")
        self._turn_buttons.append(card)

    def _request_buttons(self, row, p, info):
        """Buttons for cards made from the user's own requests: a notice or a goal action. (A "choose" card is
        from an earlier version, which asked which goal was meant; it can only be closed now.)"""
        pid, kind = p["id"], p["kind"]
        if kind in ("notice", "choose"):
            ttk.Button(row, text="OK", command=lambda: self._acknowledge(pid)).pack(side="left")
            return
        if kind == "goal_delete":
            label, command = "Delete goal…", lambda: self._confirm_delete(p, info)
        elif kind == "goal_complete":
            label, command = "Complete goal", lambda: self._accept(pid)
        else:
            label = {"active": "Resume goal", "paused": "Pause goal", "closed": "Close goal"}[p["payload"]["status"]]
            command = lambda: self._accept(pid)            # noqa: E731
        button = ttk.Button(row, text=label, style="Accent.TButton", command=command)
        button.pack(side="left")
        if info["stale"]:
            button.state(["disabled"])

    # ---------------------------------------------------------------- messages for Dot
    DOT_STATUS = {
        "sending": "Sending to Dot…",
        "sent": "✓ Sent to Dot. Slack confirmed it.",
        "unknown": "Delivery unknown: Slack didn't confirm. Check your DM with Dot before sending it again.",
        "handoff": "Slack doesn't allow sending automatically here. Copy the text and paste it in your DM with "
                   "Dot.",
        "not_sent": "Not sent.",
    }

    def _dot_status(self, card, p, width):
        t = self.theme
        state = self.ctl.dot_card_state(p)
        lines = []
        if state:
            lines.append(self.DOT_STATUS[state] + (f" {p['payload']['message']}" if state == "not_sent"
                                                   and p["payload"].get("message") else ""))
        elif self.ctl.dot_destination() is None:
            lines.append("Not sent: Send to Dot isn't set up yet. Set it up in Settings, then send it from here.")
        if p["payload"].get("from_request"):
            lines.append("The answer didn't include a message for Dot, so your own words are used.")
        for line in lines:
            ttk.Label(card, text=line, style="Panel.Muted.TLabel", wraplength=width - t.s(24),
                      justify="left").pack(anchor="w", padx=t.s(12), pady=(t.s(4), 0))

    def _dot_buttons(self, row, p):
        t, pid = self.theme, p["id"]
        state = self.ctl.dot_card_state(p)
        if state == "sending":
            return
        if state in ("sent", "unknown", "handoff"):
            if state == "handoff":
                ttk.Button(row, text="Copy and open Slack", style="Accent.TButton",
                           command=lambda: self._dot_handoff(p)).pack(side="left")
            else:
                ttk.Button(row, text="Open in Slack", command=self._open_dot).pack(side="left")
            if state == "unknown":
                ttk.Button(row, text="Send again…", command=lambda: self._send_dot(pid, again=True)).pack(
                    side="left", padx=(t.s(6), 0))
            return
        if self.ctl.dot_destination() is None:
            ttk.Button(row, text="Set up Send to Dot", style="Accent.TButton",
                       command=lambda: self.app.show_page("settings")).pack(side="left")
        else:
            ttk.Button(row, text="Try again" if state == "not_sent" else "Send to Dot", style="Accent.TButton",
                       command=lambda: self._send_dot(pid)).pack(side="left")
        ttk.Button(row, text="Edit…", command=lambda: self._edit_dot(p)).pack(side="left", padx=(t.s(6), 0))
        ttk.Button(row, text="Dismiss", command=lambda: self._dismiss(pid)).pack(side="left", padx=(t.s(6), 0))

    def _send_dot(self, pid, again=False):
        from tkinter import messagebox
        if again and not messagebox.askyesno(
                "Send again?", "Slack didn't confirm the first send, so it may already be in your DM with Dot. "
                "Check Slack first. Send it again anyway?", parent=self.frame):
            return
        try:
            outcome = self.ctl.send_dot_card(pid, again=again)
        except (ValueError, RuntimeError) as e:
            self.app.announce(str(e))
            return
        self.app.announce("Sending to Dot…" if outcome == "sending" else "Copy the text and paste it in Slack")
        self.render_transcript()

    def _edit_dot(self, p):
        from tkinter import simpledialog
        text = simpledialog.askstring("Message for Dot", "Exactly this text will be sent to Dot:",
                                      initialvalue=p["payload"]["text"], parent=self.frame)
        if text is None:
            return
        try:
            self.ctl.edit_dot_card(p["id"], text)
        except ValueError as e:
            self.app.announce(str(e))
            return
        self.render_transcript()

    def _dot_handoff(self, p):
        self.frame.clipboard_clear()
        self.frame.clipboard_append(p["payload"]["text"])
        self._open_dot()
        self.app.announce("The text is on the clipboard. Paste it in your DM with Dot and send it there.")

    def _open_dot(self):
        try:
            self.ctl.open_dot_conversation()
        except (ValueError, OSError) as e:
            self.app.announce(f"Slack couldn't be opened: {e}")

    def _confirm_delete(self, p, info):
        from tkinter import messagebox
        if messagebox.askyesno("Delete goal", f"{info['title']}?\n\n{info['detail']}", parent=self.frame):
            self._accept(p["id"])

    def _acknowledge(self, pid):
        self.ctl.acknowledge(pid)
        self.render_transcript()

    def _accept(self, pid, payload=None):
        try:
            result = self.ctl.accept_proposal(pid, payload)
        except ValueError as e:
            self.app.announce(str(e))
            return
        self.app.announce("Saved")
        self.app.refresh_progress()
        self.render_transcript()
        if result.get("goal_ready"):
            self.app.pages["goals"].offer_completion(result["goal_ready"])

    def _dismiss(self, pid):
        self.ctl.dismiss_proposal(pid)
        self.app.announce("Dismissed. Nothing was saved.")
        self.render_transcript()

    def _edit_note(self, p):
        from tkinter import simpledialog
        text = simpledialog.askstring("Note", "Note:", initialvalue=p["payload"]["text"], parent=self.frame)
        if text and text.strip():
            self._accept(p["id"], {**p["payload"], "text": text.strip()})

    def _adjust_goal(self, p):
        from app.ui.goal_dialog import adjust_goal
        payload = adjust_goal(self.app, p["payload"])
        if payload is not None:
            self._accept(p["id"], payload)

    def _adjust_goal_change(self, p):
        from app.ui.goal_dialog import adjust_goal_change
        payload = adjust_goal_change(self.app, p["payload"])
        if payload is not None:
            self._accept(p["id"], payload)

    def _turn_button(self, label, command):
        b = ttk.Button(self.text, text=label, style="Link.TButton", command=command, cursor="hand2")
        self.text.window_create("end", window=b, align="center")
        self._turn_buttons.append(b)

    def _at_bottom(self):
        return self.text.yview()[1] >= 0.999

    def _on_text_scroll(self, first, last):
        self.scroll.set(first, last)
        if float(last) >= 0.999:
            self.jump_btn.place_forget()

    def jump_latest(self):
        self.text.see("end")
        self.jump_btn.place_forget()

    def follow_next(self):
        self._follow = True

    def show_source(self, turn_id):
        self._source_turn = turn_id
        self.render_transcript()

    def clear_source(self):
        if self._source_turn:
            self._source_turn = None
            self.render_transcript()

    def _on_text_resize(self, event):
        side = max(self.theme.s(24), (event.width - self.theme.s(MAX_COLUMN)) // 2)
        if int(self.text.cget("padx")) != side:
            self.text.configure(padx=side)

    def _center_composer(self, event):
        side = max(self.theme.s(24), (event.width - self.theme.s(MAX_COLUMN)) // 2)
        self.composer_col.pack_configure(padx=side)

    def _readonly_key(self, event):
        if event.state & 0x4 and event.keysym.lower() in ("c", "a"):
            return None
        if event.keysym in ("Up", "Down", "Prior", "Next", "Home", "End", "Left", "Right", "Tab"):
            return None
        return "break"

    # ================================================================ composer
    def _set_input(self, text):
        self.input.delete("1.0", "end")
        if text:
            self.input.insert("1.0", text)
        self.input.edit_modified(False)
        self._resize_input()

    def _on_modified(self, _event):
        if not self.input.edit_modified():
            return
        self.input.edit_modified(False)
        self._resize_input()
        if self._draft_job:
            self.frame.after_cancel(self._draft_job)
        self._draft_job = self.frame.after(600, self._save_draft)

    def _save_draft(self):
        self._draft_job = None
        s = self.ctl.session()
        if s and s["state"] in ("ended", "reviewed"):
            return
        changed = self.ctl.set_draft(self.input.get("1.0", "end-1c"))
        if changed:
            self.app.sessions.refresh()
            self.refresh(keep_input=True)
        self.refresh_context_count()

    def flush_draft(self):
        if self._draft_job:
            self.frame.after_cancel(self._draft_job)
            self._save_draft()

    def _resize_input(self):
        try:
            lines = self.input.count("1.0", "end", "displaylines")[0]
        except (tk.TclError, TypeError):
            lines = int(self.input.index("end-1c").split(".")[0])
        avail = max(1, self.frame.winfo_height() - self.header.winfo_height())
        want = composer_lines(lines, avail, self.theme.line_px())
        if int(self.input.cget("height")) != want:
            self.input.configure(height=want)

    # ================================================================ dictation
    def toggle_dictation(self):
        state = self.ctl.dictation_state()
        if state == "recording":
            self.stop_dictation()
        elif state is None:
            self.start_dictation()

    def start_dictation(self):
        from app.dictation import DictationError
        try:
            self._dictation_id = self.ctl.start_dictation()
        except DictationError as e:
            self.app.announce(str(e))
            if "Settings" in str(e):
                self.app.show_page("settings")
            return
        except RuntimeError as e:
            self.app.announce(str(e))
            return
        self.app.announce("Recording. Click Stop when you're done; nothing is sent.")
        self._show_dictation()

    def stop_dictation(self):
        if self.ctl.dictation_state() != "recording":
            return
        # The transcript goes where the cursor is now; the mark moves with edits made while transcribing.
        self.input.mark_set("dictation", "insert")
        self.input.mark_gravity("dictation", "left")
        self.ctl.stop_dictation()
        self._show_dictation()
        self.app.pump()

    def cancel_dictation(self):
        self.ctl.cancel_dictation()
        self._dictation_id = None
        self._show_dictation()
        self.app.announce("Dictation cancelled. Your draft is unchanged.")

    def _show_dictation(self):
        if self._dictation_job:
            self.frame.after_cancel(self._dictation_job)
            self._dictation_job = None
        state = self.ctl.dictation_state()
        if state is None:
            self.dictation_bar.pack_forget()
            self.mic_btn.configure(text="Dictate")
            self.theme.use_image(self.mic_btn, "mic")
            self.mic_btn.state(["!disabled"])
            return
        if not self.dictation_bar.winfo_manager() and self.input.winfo_manager():
            self.dictation_bar.pack(fill="x", before=self.input, pady=(self.theme.s(6), 0))
        if state == "recording":
            secs = int(self.ctl.dictation_elapsed())
            self.dictation_lbl.configure(text=f"● Recording {secs // 60}:{secs % 60:02d} · nothing is sent")
            self.mic_btn.configure(text="Stop dictation")
            self.theme.use_image(self.mic_btn, "stop")
            self.mic_btn.state(["!disabled"])
            if self.ctl.dictation_full():
                self.app.announce("The recording reached five minutes and stopped.")
                self.stop_dictation()
                return
            self._dictation_job = self.frame.after(250, self._show_dictation)
        else:
            self.dictation_lbl.configure(text="Transcribing on this computer… you can keep editing")
            self.mic_btn.configure(text="Transcribing…")
            self.theme.use_image(self.mic_btn, "mic")
            self.mic_btn.state(["disabled"])

    def on_dictation_done(self, event):
        """Inserts the transcript at the saved cursor position, keeping everything else in the draft."""
        if event.data.get("id") != self._dictation_id:
            return
        self._dictation_id = None
        self._show_dictation()
        text = event.data.get("text", "").strip()
        if not text:
            self.app.announce("No speech was recognised. Your draft is unchanged.")
            return
        at = "dictation" if "dictation" in self.input.mark_names() else "insert"
        before = self.input.get(f"{at} -1c", at)
        after = self.input.get(at, f"{at} +1c")
        if before and not before.isspace():
            text = " " + text
        if after and not after.isspace() and after not in ".,;:!?)":
            text = text + " "
        self.input.insert(at, text)
        self.input.mark_set("insert", f"{at} + {len(text)}c")
        self.input.see("insert")
        self.input.focus_set()
        self.app.announce("Dictation added to your draft. Edit it, then press Send when you're ready.")

    def on_dictation_failed(self, event):
        if event.data.get("id") != self._dictation_id:
            return
        self._dictation_id = None
        self._show_dictation()
        self.app.announce(event.data.get("message", "Dictation failed. Your draft is unchanged."))

    def _enter_send(self, _event):
        """Enter sends. While a reply is being prepared it does nothing, so a stray Enter never stops it
        (the Stop button does that)."""
        if self.ctl.preparing is not None or (self.ctl.pending is not None and
                                              self.ctl.pending[0] == self.ctl.current.id):
            self.app.announce("A reply is being prepared. Press Stop to cancel it.")
        else:
            self.send_or_stop()
        return "break"

    def _new_line(self, _event):
        if self.input.tag_ranges("sel"):
            self.input.delete("sel.first", "sel.last")
        self.input.insert("insert", "\n")
        self.input.see("insert")
        return "break"

    def _focus_next(self, _event):
        self.input.tk_focusNext().focus_set()
        return "break"

    def _focus_prev(self, _event):
        self.input.tk_focusPrev().focus_set()
        return "break"

    def focus_composer(self):
        if self.input.winfo_ismapped():
            self.input.focus_set()

    def _mode_changed(self):
        try:
            self.ctl.set_mode(self.mode_var.get())
        except ValueError:
            self.mode_var.set(self.ctl.current.mode)
            return
        self.refresh(keep_input=True)
        if self.ctl.current.mode == "yapping":
            self.app.announce("Yapping: talk about any topic for fun. Nothing is written to your contexts or "
                              "goals when you close it.")
        else:
            self.app.announce("Formal: a reflection session, saved to your contexts and goals when it ends.")

    def _storage_changed(self):
        try:
            self.ctl.set_persistence(self.storage_var.get())
        except ValueError:
            self.storage_var.set(self.ctl.current.persistence)
        self.refresh(keep_input=True)

    def _settings_changed(self, **changes):
        self.ctl.set_settings(**changes)
        self._update_feeling_button()
        if self.ctl.current.id is None:
            self.setup_lbl.configure(text=self._setup_text())
        if "approach" in changes or "style" in changes:
            self.frame.after_idle(self._build_options_menu)   # not while its own menu entry is running
            if "style" in changes:
                self.frame.after_idle(lambda: self.refresh(keep_input=True))
        if "feeling" in changes:
            self.focus_composer()
            self.app.announce(f"Feeling set to {changes['feeling'].label}")
        elif "approach" in changes:
            label = approaches.resolve(changes["approach"]).label
            self.app.announce(f"Reflection approach set to {label} for your next message")
        elif "style" in changes:
            self.app.announce(f"Yapping style set to {yapping.resolve(changes['style']).label} for your next "
                              "message")
        else:
            self.app.announce("Session options updated for the next reply")

    def _setup_text(self):
        s = self.ctl.current.settings
        if self.ctl.current.mode == "yapping":
            return f"{s.depth.label} · {yapping.resolve(s.style).label}"
        return f"{s.depth.label} · {approaches.resolve(s.approach).label}"

    # ================================================================ intents
    def send_or_stop(self):
        if self.ctl.preparing is not None or (self.ctl.pending is not None and
                                              self.ctl.pending[0] == self.ctl.current.id):
            self.ctl.stop()
            return
        text = self.input.get("1.0", "end-1c")
        if not text.strip():
            self.app.announce("Write a message first")
            return
        if self.ctl.current.settings.feeling is None and self.ctl.current.mode != "yapping":
            self.app.announce("Choose how you're feeling before the first reply. You can also write without "
                              "a reply.")
            self.feeling_btn.focus_set()
            return
        if self.ctl.model_status in ("unavailable", "model_missing") and self.ctl.current.route != "remote":
            self.app.announce(STATUS_TEXT[self.ctl.model_status])
            return
        if self.ctl.current.route == "remote":
            try:
                self.ctl.prepare_remote(text)
            except (ValueError, RuntimeError) as e:
                self.app.announce(str(e))
                return
            self.refresh_status()
            self.app.pump()
            return
        result = self.ctl.send(text)
        self._after_send(result)

    def _after_send(self, result):
        self._set_input("")
        self.follow_next()
        self._source_turn = None
        self.refresh(keep_input=True)
        self.app.sessions.refresh()
        self.app.pump()
        if result["danger"]:
            self.show_help()

    # ---------------------------------------------------------------- remote-assisted events
    def on_remote_review(self):
        request = self.ctl.prepared_request()
        if request is None:
            return
        self.refresh_status()
        approved = remote_preview.review(self.app, request, self.ctl.prepared.provider_id)
        if approved is None:
            self.ctl.decline_remote()
            self._offer_alternatives("Nothing was sent. Your message is still in the composer.")
            return
        self._after_send(self.ctl.approve_remote(approved))

    def on_remote_failed(self, message):
        self.refresh_status()
        self._offer_alternatives(f"{message} Nothing was sent. Your message is still in the composer.")

    def _offer_alternatives(self, message):
        choice = self.app.choose("Not sent", message, ["Keep editing", "Reply locally instead",
                                                       "Write without a reply"])
        if choice == "Reply locally instead":
            self._set_route("local")
            self.send_or_stop()
        elif choice == "Write without a reply":
            self.write_journal()
        else:
            self.focus_composer()

    def write_journal(self):
        text = self.input.get("1.0", "end-1c")
        if not text.strip():
            self.app.announce("Write something first")
            return
        self.ctl.write_journal(text)
        self._set_input("")
        self.follow_next()
        self.refresh(keep_input=True)
        self.app.sessions.refresh()
        if safety.danger_cue(text):
            self.show_help()
        self.app.announce("Saved without a reply")

    def retry(self, turn_id):
        if self.ctl.model_status in ("unavailable", "model_missing"):
            self.ctl.check_model()
            self.app.pump()
            self.app.announce("Checking the local model again. Try once it is available.")
            return
        self.ctl.retry(turn_id)
        self.follow_next()
        self.refresh(keep_input=True)
        self.app.pump()

    def edit_failed(self, turn_id):
        text = self.ctl.edit_failed(turn_id)
        current = self.input.get("1.0", "end-1c").strip()
        self._set_input(text + ("\n\n" + current if current else ""))
        self.refresh(keep_input=True)
        self.focus_composer()

    def continue_session(self):
        s = self.ctl.session()
        if not s or s["state"] != "reviewed":
            return
        self.ctl.continue_session(s["id"])
        self.app.after_return_to_chat()
        self.app.announce("Session continued. Write when you're ready.")
        self.focus_composer()

    def end_session(self):
        s = self.ctl.session()
        if not s or s["state"] != "open":
            return
        if self.ctl.pending is not None:
            self.app.announce("Wait for the reply or press Stop before ending the session.")
            return
        draft = self.input.get("1.0", "end-1c")
        final = ""
        if draft.strip():
            choice = self.app.choose("Unsent text",
                                     "You have text that hasn't been sent. What should happen to it?",
                                     ["Save as final journal entry", "Return to draft"])
            if choice != "Save as final journal entry":
                self.focus_composer()
                return
            final = draft
        self.ctl.end_session(final)
        self._set_input("")
        self.refresh()
        self.app.sessions.refresh()
        if self.ctl.current.mode == "yapping":
            self.app.announce("Yapping session closed. Nothing was written to your contexts or goals.")
            return
        self.app.show_page("summary")
        self.app.pump()

    # ================================================================ help card
    def toggle_help(self):
        if self.help_card.winfo_ismapped():
            self.hide_help()
        else:
            self.show_help(opener=self.help_btn)

    def show_help(self, opener=None):
        self._help_opener = opener or self.frame.focus_get()
        width = min(self.middle.winfo_width() - self.theme.s(48), self.theme.s(560))
        self.help_card.place(relx=0.5, rely=1.0, y=-self.theme.s(16), anchor="s", width=max(width, 280))
        self.help_card.lift()
        self.app.announce("Help card opened")

    def hide_help(self):
        self.help_card.place_forget()
        if self._help_opener is not None:
            try:
                self._help_opener.focus_set()
            except tk.TclError:
                pass
