"""Main window: three columns, responsive drawers, centre pages and the event pump."""
import tkinter as tk
from tkinter import messagebox, ttk

from app import APP_NAME
from app.paths import asset
from app.phone_api import PhoneApi
from app.phone_auth import PhoneAccount
from app.phone_server import DEFAULT_PORT, Bridge, PhoneServer
from app.ui.conversation import ConversationPage
from app.ui.layout import drawer_width, panel_modes
from app.ui.pages import SettingsPage
from app.ui.planning_pages import AchievementsPage, ContextsPage, GoalsPage, ProgressPage
from app.ui.panels import PROGRESS_WIDTH, SESSIONS_WIDTH, ProgressPanel, SessionsPanel
from app.ui.review import ReviewPage
from app.ui.theme import Theme
from app.ui.widgets import mouse_button_held

PUMP_MS = 50
PHONE_POLL_MS = 100


class AppWindow:
    phone_host = "0.0.0.0"        # the phone server listens on every network address of this computer
    def __init__(self, root, controller):
        self.root = root
        self.ctl = controller
        controller.listener = self.on_event
        root.title(APP_NAME)
        try:
            root.iconbitmap(default=asset("app.ico"))
        except tk.TclError:
            pass
        self.theme = Theme(root, controller.pref("theme"), int(controller.pref("text_scale")))
        t = self.theme
        root.configure(bg=t.c["background"])
        t.paint(root, bg="background")
        width = min(t.s(1280), root.winfo_screenwidth() - t.s(40))
        height = min(t.s(800), root.winfo_screenheight() - t.s(80))
        root.geometry(f"{width}x{height}")
        root.minsize(t.s(560), t.s(520))
        self.prefs_hidden = {"sessions": controller.pref("sessions_hidden") == "1",
                             "progress": controller.pref("progress_hidden") == "1"}
        self.modes = (None, None)
        self.open_drawer = None
        self.drawer_opener = None
        self._pump_job = None
        self._resize_job = None
        self._layout_job = None
        self._page_size = None
        self.page_name = "conversation"
        self.phone = None              # the phone access server while it runs
        self._phone_job = None

        root.grid_propagate(False)   # the window size is the user's; never let docking changes resize it
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)
        self.sessions = SessionsPanel(root, self)
        self.progress_panel = ProgressPanel(root, self)
        self.left_border = t.frame(root, "border", width=1)
        self.right_border = t.frame(root, "border", width=1)
        self.center = t.frame(root)
        self.center.grid(row=0, column=1, sticky="nsew")
        self.conversation = ConversationPage(self.center, self)
        self.pages = {"conversation": self.conversation, "goals": GoalsPage(self.center, self),
                      "progress": ProgressPage(self.center, self), "settings": SettingsPage(self.center, self),
                      "summary": ReviewPage(self.center, self), "contexts": ContextsPage(self.center, self),
                      "achievements": AchievementsPage(self.center, self)}
        self.center.bind("<Configure>", self._center_resized)
        root.bind("<Configure>", self._root_resized)
        self._bind_keys()
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.show_page("conversation")
        self.sessions.refresh()
        self.progress_panel.refresh()
        self.conversation.refresh()
        self.apply_layout(width)
        self.ctl.check_model()
        if self.ctl.remote_provider_id():
            self.ctl.check_providers()    # only when remote-assisted chat was set up; starts the client once
        self.pump()
        root.after(50, self.conversation.feeling_btn.focus_set)

    # ================================================================ layout
    def _root_resized(self, event):
        # Grid relayout is unreliable if slaves are removed inside the master's own <Configure>
        # handler, so the docking change runs once at idle time.
        if event.widget is self.root and self._layout_job is None:
            self._layout_job = self.root.after_idle(self._layout_idle)

    def _layout_idle(self):
        self._layout_job = None
        self.apply_layout(self.root.winfo_width())

    def apply_layout(self, width):
        logical = int(width / self.theme.px)
        modes = panel_modes(logical, self.prefs_hidden["sessions"], self.prefs_hidden["progress"])
        if modes == self.modes:
            return
        self.close_drawer()
        self.modes = modes
        s_mode, p_mode = modes
        if s_mode == "docked":
            self.sessions.frame.grid(row=0, column=0, sticky="ns")
            self.left_border.grid(row=0, column=0, sticky="nse")
        else:
            self.sessions.frame.grid_remove()
            self.left_border.grid_remove()
        if p_mode == "docked":
            self.progress_panel.frame.grid(row=0, column=2, sticky="ns")
            self.right_border.grid(row=0, column=2, sticky="nsw")
        else:
            self.progress_panel.frame.grid_remove()
            self.right_border.grid_remove()
        self.sessions.hide_btn.configure(text="" if s_mode == "docked" else "Close", compound="left")
        self.progress_panel.hide_btn.configure(text="Hide" if p_mode == "docked" else "Close")
        self.conversation.update_header_buttons(s_mode, p_mode)

    def progress_undocked(self):
        return self.modes[1] not in (None, "docked")

    def toggle_panel(self, name, opener=None):
        mode = self.modes[0 if name == "sessions" else 1]
        if mode == "hidden":
            self.prefs_hidden[name] = False
            self.ctl.set_pref(f"{name}_hidden", "0")
            self.modes = (None, None)
            self.apply_layout(self.root.winfo_width())
        elif mode == "drawer":
            if self.open_drawer == name:
                self.close_drawer()
            else:
                self.show_drawer(name, opener)

    def hide_panel(self, name):
        if self.open_drawer == name:
            self.close_drawer()
            return
        self.prefs_hidden[name] = True
        self.ctl.set_pref(f"{name}_hidden", "1")
        self.modes = (None, None)
        self.apply_layout(self.root.winfo_width())

    def show_drawer(self, name, opener=None):
        self.close_drawer()
        panel = self.sessions if name == "sessions" else self.progress_panel
        pref = self.theme.s(SESSIONS_WIDTH if name == "sessions" else PROGRESS_WIDTH)
        width = drawer_width(pref, self.root.winfo_width())
        if name == "sessions":
            panel.frame.place(in_=self.root, x=0, y=0, relheight=1, width=width)
        else:
            panel.frame.place(in_=self.root, relx=1.0, y=0, relheight=1, width=width, anchor="ne")
        panel.frame.lift()
        self.open_drawer = name
        self.drawer_opener = opener
        target = panel.tree if name == "sessions" else panel.hide_btn
        target.focus_set()

    def close_drawer(self):
        if not self.open_drawer:
            return
        panel = self.sessions if self.open_drawer == "sessions" else self.progress_panel
        panel.frame.place_forget()
        self.open_drawer = None
        if self.drawer_opener is not None:
            try:
                self.drawer_opener.focus_set()
            except tk.TclError:
                pass
        self.drawer_opener = None

    # ================================================================ pages
    def show_page(self, name, **kw):
        self.close_drawer()
        if self.page_name == "conversation" and name != "conversation":
            self.conversation.flush_draft()
        for key, page in self.pages.items():
            if key != name:
                page.frame.place_forget()
        page = self.pages[name]
        page.frame.place(in_=self.center, x=0, y=0, relwidth=1, relheight=1)
        self.page_name = name
        if name != "conversation":
            page.refresh(**kw)
            if hasattr(page, "scroll"):
                page.scroll.to_top()
        else:
            self.conversation.focus_composer()

    def back_to_conversation(self):
        self.conversation.clear_source()
        self.show_page("conversation")

    def _center_resized(self, event):
        """While a window edge is being dragged, hold the page at its size and lay out once on release
        (EM_improvement.md #5)."""
        page = self.pages[self.page_name].frame
        if mouse_button_held():
            if self._page_size is None:
                self._page_size = (page.winfo_width(), page.winfo_height())
                page.place_configure(relwidth=0, relheight=0, width=self._page_size[0],
                                     height=self._page_size[1])
            if self._resize_job is None:
                self._resize_job = self.root.after(PUMP_MS, self._finish_resize)

    def _finish_resize(self):
        self._resize_job = None
        if mouse_button_held():
            self._resize_job = self.root.after(PUMP_MS, self._finish_resize)
            return
        self._page_size = None
        self.pages[self.page_name].frame.place_configure(width=0, height=0, relwidth=1, relheight=1)

    # ================================================================ intents from panels
    def new_session(self):
        self.conversation.flush_draft()
        self.ctl.new_session()
        self.conversation.refresh()
        self.sessions.refresh()
        self.show_page("conversation")
        self.conversation.feeling_btn.focus_set()

    def open_session(self, sid):
        if sid == self.ctl.current.id and self.page_name == "conversation":
            self.close_drawer()
            return
        self.conversation.flush_draft()
        self.ctl.open_session(sid)
        self.conversation.follow_next()
        self.conversation._source_turn = None
        self.conversation.refresh()
        self.sessions.refresh()
        s = self.ctl.session()
        self.show_page("summary" if s and s["state"] == "ended" else "conversation")

    def view_source(self, turn_id):
        self.conversation.show_source(turn_id)
        self.show_page("conversation")
        self.announce("Showing the source. Use Back to conversation… or Session summary to return.")

    def delete_session_dialog(self, sid):
        info = self.ctl.deletion_preview(sid)
        if info is None:
            return
        lines = [f"Delete “{info['title']}”?", "", f"• {info['turns']} turns"]
        if info["has_summary"]:
            lines.append("• its saved summary")
        if info["drafts"]:
            lines.append(f"• {info['drafts']} review draft(s)")
        if info["derived_only"]:
            lines.append(f"• {len(info['derived_only'])} approved item(s) that only came from this chat:")
            lines += [f"    – {d['text']}" for d in info["derived_only"][:6]]
        if info["shared"]:
            lines.append(f"• {len(info['shared'])} item(s) also supported by other chats keep those sources")
        lines += ["", "This cannot be undone. Exports and earlier backups are not affected."]
        buttons = ["Delete chat and derived items", "Cancel"]
        if info["derived_only"]:
            buttons.insert(1, "Delete chat, keep items")
        choice = self.choose("Delete chat", "\n".join(lines), buttons)
        if choice in ("Delete chat and derived items", "Delete chat, keep items"):
            self.ctl.delete_session(sid, keep_derived=choice == "Delete chat, keep items")
            self.after_restore()
            self.announce("Chat deleted")

    # ================================================================ settings
    def set_theme(self, pref):
        self.ctl.set_pref("theme", pref)
        focus = self.root.focus_get()
        self.theme.set_preference(preference=pref)
        self.root.configure(bg=self.theme.c["background"])
        self.conversation._build_feeling_menu()
        self.conversation.refresh(keep_input=True)
        self.progress_panel.refresh()
        self.sessions.refresh()
        self.pages[self.page_name].refresh() if self.page_name != "conversation" else None
        if focus:
            try:
                focus.focus_set()
            except tk.TclError:
                pass

    def set_text_scale(self, scale):
        self.ctl.set_pref("text_scale", scale)
        self.theme.set_preference(text_scale=scale)
        self.conversation.refresh(keep_input=True)

    def set_model(self, model):
        self.ctl.set_pref("model", model)
        self.check_model()

    def check_model(self):
        self.ctl.model_status = "checking"
        self.ctl.check_model()
        self.pump()

    def check_providers(self):
        self.ctl.provider_status = {}
        self.ctl.check_providers()
        self.pump()
        if self.page_name == "settings":
            self.pages["settings"].refresh()

    # ================================================================ refresh hooks
    def refresh_progress(self):
        self.progress_panel.refresh()
        self.conversation.refresh_context_count()

    def after_review(self):
        self.progress_panel.refresh()
        self.sessions.refresh()
        self.conversation.refresh(keep_input=True)
        self.pages["summary"].refresh()

    def after_return_to_chat(self):
        self.sessions.refresh()
        self.conversation.refresh()
        self.show_page("conversation")

    def after_restore(self):
        self.sessions.refresh()
        self.progress_panel.refresh()
        self.conversation.refresh()
        self.show_page("conversation")

    # ================================================================ background results
    def pump(self):
        if self._pump_job is not None:
            return
        self._pump_job = self.root.after(PUMP_MS, self._drain)

    def _drain(self):
        self._pump_job = None
        if self.ctl.jobs.drain():
            self.pump()

    def on_event(self, event):
        conv = self.conversation
        if self.phone is not None:
            self.phone.api.on_event(event)
            self.phone.bridge.changed()       # wakes phones waiting for a reply or summary
        if self._on_side_event(event):
            return
        if event.kind == "providers_checked":
            if self.page_name == "settings":
                self.pages["settings"].refresh()
            conv.refresh_context_count()
            return
        if event.kind in ("remote_review", "remote_failed", "remote_sent") and event.data.get("origin") == "phone":
            # The phone reviews its own requests and shows its own errors; here the window just keeps up.
            if event.session_id == self.ctl.current.id:
                conv.refresh(keep_input=True)
            self.sessions.refresh()
            self.pump()
            return
        if event.kind == "remote_review":
            if event.session_id == (self.ctl.current.id or ""):
                self.root.after_idle(conv.on_remote_review)
            return
        if event.kind == "remote_failed":
            conv.on_remote_failed(event.data.get("message", ""))
            return
        if event.kind == "remote_sent":
            conv._after_send(event.data)
            return
        if event.kind == "remote_blocked":
            self.announce("This session's remote conversation can't be continued; it is local only now.")
            conv.refresh_context_count()
        if event.kind == "model_status":
            conv.refresh_status()
            if not self.ctl.turns():
                conv.render_transcript()
            if self.page_name == "settings":
                self.pages["settings"].refresh()
            return
        if event.kind in ("review_ready", "review_failed"):
            self.pages["summary"].on_review_event(event)
            if event.session_id == self.ctl.current.id and self.page_name == "summary":
                self.pages["summary"].refresh()
            if event.kind == "review_ready" and event.data.get("committed"):
                self.after_review()
                rec = (self.ctl.last_commit(event.session_id) or {}).get("record", {})
                n = len(rec.get("contexts", []))
                self.announce(f"Session saved: summary, {n} context update{'s' if n != 1 else ''}"
                              f" and {len(rec.get('notes', []))} goal note(s)")
            elif event.kind == "review_ready":
                self.announce("Summary ready. Choose whether to save it to this device.")
            else:
                self.announce("The summary couldn't be written")
            return
        if event.session_id == self.ctl.current.id:
            conv.render_transcript()
        conv.refresh_status()
        self.sessions.refresh()
        if event.kind == "reply":
            n = event.data.get("proposals", 0)
            self.announce("Reply ready" + (f" with {n} suggestion{'s' if n != 1 else ''} to review" if n else ""))
            self.progress_panel.refresh()
        elif event.kind == "reply_failed":
            msg = event.data.get("message")
            self.announce("Reply unavailable" + (f" ({msg})" if msg and event.data.get("code") != "malformed" else "")
                          + ". Retry or edit the message.")
        elif event.kind == "reply_stopped":
            self.announce("Stopped")

    def _on_side_event(self, event):
        """Send to Dot and dictation events. Returns True when handled."""
        kind = event.kind
        if kind == "dot_result":
            self.announce({"sent": "Sent to Dot", "unknown": "Delivery to Dot unknown: check Slack",
                           "handoff": "Send to Dot needs a manual handoff",
                           }.get(event.data["state"], "The message to Dot wasn't sent"))
            if event.session_id == self.ctl.current.id:
                self.conversation.render_transcript()
            return True
        if kind == "dot_setup":
            self.pages["settings"].dot_message = ("" if event.data["ok"] else event.data["message"])
            self.announce("Send to Dot is set up" if event.data["ok"] else "Send to Dot isn't set up")
            if self.page_name == "settings":
                self.pages["settings"].refresh()
            return True
        if kind in ("dictation_done", "dictation_failed"):
            (self.conversation.on_dictation_done if kind == "dictation_done"
             else self.conversation.on_dictation_failed)(event)
            return True
        if kind in ("speech_installed", "speech_install_failed"):
            self.announce("Speech model installed. Dictation works offline now." if kind == "speech_installed"
                          else event.data.get("message", "The speech model wasn't installed."))
            if self.page_name == "settings":
                self.pages["settings"].refresh()
            return True
        return False

    def announce(self, text):
        """One accessible status message without moving focus."""
        self.conversation.status_lbl.configure(text=text)

    # ================================================================ dialogs
    def choose(self, title, message, buttons):
        """Small modal dialog with named buttons. Returns the chosen label or None."""
        t = self.theme
        win = tk.Toplevel(self.root)
        win.title(title)
        win.transient(self.root)
        t.paint(win, bg="background")
        result = {"value": None}
        msg = ttk.Label(win, text=message, wraplength=t.s(460), justify="left")
        msg.pack(padx=t.s(20), pady=(t.s(18), t.s(12)), anchor="w")
        row = t.frame(win)
        row.pack(fill="x", padx=t.s(20), pady=(0, t.s(16)))
        first = None
        for i, label in enumerate(buttons):
            b = ttk.Button(row, text=label, style="Accent.TButton" if i == 0 else "TButton",
                           command=lambda v=label: (result.update(value=v), win.destroy()))
            b.pack(side="left", padx=(0, t.s(8)))
            first = first or b
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.grab_set()
        first.focus_set()
        self.root.wait_window(win)
        return result["value"]

    # ================================================================ keyboard
    def _bind_keys(self):
        r = self.root
        r.bind_all("<Control-n>", lambda e: self.new_session())
        r.bind_all("<Control-N>", lambda e: self.new_session())
        r.bind_all("<Control-l>", lambda e: (self.show_page("conversation"), self.conversation.focus_composer()))
        r.bind_all("<F6>", lambda e: self._cycle_region(1))
        r.bind_all("<Shift-F6>", lambda e: self._cycle_region(-1))
        r.bind_all("<Escape>", self._escape, add="+")

    def _escape(self, _event):
        if self.conversation.help_card.winfo_ismapped():
            self.conversation.hide_help()
        elif self.open_drawer:
            self.close_drawer()

    def _cycle_region(self, step):
        regions = []
        if self.sessions.frame.winfo_ismapped():
            regions.append(self.sessions.tree)
        page = self.pages[self.page_name]
        if self.page_name == "conversation":
            regions += [self.conversation.text, self.conversation.input]
        else:
            regions.append(page.frame)
        if self.progress_panel.frame.winfo_ismapped():
            regions.append(self.progress_panel.hide_btn)
        regions = [w for w in regions if w.winfo_ismapped()]
        if not regions:
            return "break"
        focus = self.root.focus_get()
        idx = next((i for i, w in enumerate(regions) if focus is not None and str(focus).startswith(str(w))), -1)
        target = regions[(idx + step) % len(regions)]
        if target is page.frame:
            target = target.tk_focusNext() or target
        target.focus_set()
        return "break"

    # ================================================================ phone access
    def phone_account(self):
        return PhoneAccount(self.ctl.secrets)

    def start_phone_server(self):
        """Starts the server phones log in to. Raises ValueError without an account, OSError when the port is
        taken."""
        if self.phone is not None:
            return
        account = self.phone_account()
        if not account.username():
            raise ValueError("Create the phone account first.")
        port = int(self.ctl.pref("phone_port") or DEFAULT_PORT)
        api = PhoneApi(self.ctl, before_switch=self.conversation.flush_draft,
                       settings_changed=self._phone_settings_changed)
        server = PhoneServer(api, Bridge(), account, host=self.phone_host, port=port)
        server.start()
        self.phone = server
        self._phone_poll()

    def stop_phone_server(self):
        server, self.phone = self.phone, None
        if self._phone_job is not None:
            self.root.after_cancel(self._phone_job)
            self._phone_job = None
        if server is not None:
            server.stop()

    def _phone_settings_changed(self):
        """The phone changed the default approach or the model: show it here, and check a new model."""
        self.pump()
        self.conversation.refresh_status()
        if self.page_name == "settings":
            self.pages["settings"].refresh()

    def _phone_poll(self):
        """Runs phone requests on this (the UI) thread while the server is on, then shows what they changed."""
        self._phone_job = None
        server = self.phone
        if server is None:
            return
        before = self.ctl.current.id
        if server.bridge.drain():
            self.pump()
            conv = self.conversation
            if self.ctl.current.id != before:          # the phone moved to another session
                conv.follow_next()
                conv._source_turn = None
                conv.refresh()
                if self.page_name == "summary":
                    self.show_page("conversation")
            else:
                conv.refresh(keep_input=True)          # new turns, or the session ended or continued
            self.sessions.refresh()
            self.progress_panel.refresh()               # a milestone ticked or a commit undone
        self._phone_job = self.root.after(PHONE_POLL_MS, self._phone_poll)

    # ================================================================ closing
    def close(self):
        self.conversation.flush_draft()
        if self.ctl.has_unsaved_session_only():
            choice = self.choose("Session-only chats", "Session-only chats and their drafts live only in "
                                                       "memory and will be lost when the app closes.",
                                 ["Keep open", "Close and discard"])
            if choice != "Close and discard":
                return
        if self.ctl.pending is not None or self.ctl.preparing is not None:
            if not messagebox.askyesno("Reply in progress", "A reply is still being prepared. Stop it and "
                                                            "close? Your message stays saved.", parent=self.root):
                return
        self.stop_phone_server()
        self.ctl.shutdown()
        self.root.destroy()
