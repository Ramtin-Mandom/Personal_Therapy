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
        self.dot_message = ""          # the last Send to Dot setup problem, shown under the form
        self.phone_message = ""        # the last Phone access problem, shown under its form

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
                            "request that you review go to the provider chosen under Providers, with your words as "
                            "you wrote them. When you ask for something to be passed to Dot and Send to Dot is set "
                            "up, that one message goes to your Slack DM with Dot. "
                            "Dictation stays on this computer. Saved chats, contexts and goals are stored in your "
                            "private app folder: "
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
        if mems:
            ttk.Label(box, text=f"Memory from earlier versions ({len(mems)})", style="Heading.TLabel").pack(
                anchor="w", pady=(t.s(12), 0))
            WrapLabel(box, text="Items approved in the old item-by-item review. They're no longer used in "
                                "replies, where only your contexts and goals count. Delete them here, or keep "
                                "them in your exports.", style="Muted.TLabel").pack(fill="x")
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
        WrapLabel(box, text="Local replies and routing (what a message needs: an answer, a message for Dot, a "
                            "change to goals) use Ollama on this computer. Model downloads are a "
                            "separate step you do in Ollama.", style="Muted.TLabel").pack(fill="x", pady=(t.s(6), 0))
        self._remote_section(box)

        self._dictation_section()
        self._dot_section()
        self._phone_section()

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

    def _dictation_section(self):
        t, ctl = self.theme, self.ctl
        box = self._section("Dictation")
        WrapLabel(box, style="Muted.TLabel", text=(
            "Click Dictate next to the message box, speak, then click Stop. The words are added to your draft at "
            "the cursor; nothing is sent until you press Send. Speech is recognised on this computer, audio stays "
            "in memory and is discarded right after, and nothing is logged.")).pack(fill="x")
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Label(row, text="Microphone").pack(side="left")
        names = ctl.mic_devices()
        choice = ctl.mic_choice()
        values = ["System default"] + names + ([choice] if choice and choice not in names else [])
        pick = ttk.Combobox(row, values=values, state="readonly", width=40, font=t.fonts["label"])
        pick.set(choice or "System default")
        pick.pack(side="left", padx=(t.s(8), 0))

        def chosen(_e):
            value = pick.get()
            ctl.set_mic("" if value == "System default" else value)
            self.app.announce(f"Microphone: {value}")
            self.refresh()

        pick.bind("<<ComboboxSelected>>", chosen)
        ttk.Button(row, text="Refresh list", style="Link.TButton", command=self.refresh).pack(side="left",
                                                                                             padx=(t.s(8), 0))
        problem = ctl.mic_problem()
        if problem:
            WrapLabel(box, text=problem, style="TLabel").pack(fill="x", pady=(t.s(4), 0))
        st = ctl.speech_status()
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        if not st["engine"]:
            text = "The speech recognizer isn't included in this copy of the app, so dictation is unavailable."
        elif st["installed"]:
            text = f"Speech model: Whisper {st['model']}, installed. Works offline."
        elif ctl.speech_install is not None:
            text = f"Downloading the Whisper {st['model']} speech model (about {st['size_mb']} MB)…"
        else:
            text = (f"Speech model: not installed. Dictation needs a one-time download of the Whisper {st['model']} "
                    f"model, about {st['size_mb']} MB, from Hugging Face. After that it works offline.")
        WrapLabel(row, text=text, style="Muted.TLabel").pack(side="left", fill="x", expand=True)
        if st["engine"] and not st["installed"] and ctl.speech_install is None:
            ttk.Button(box, text=f"Download speech model ({st['size_mb']} MB)", command=self._install_speech).pack(
                anchor="w", pady=(t.s(6), 0))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Label(row, text="Run on").pack(side="left")
        device = tk.StringVar(value=ctl.pref("dictation_device") or "cpu")
        for value, label in (("cpu", "CPU (recommended while the local chat model uses the GPU)"),
                             ("cuda", "GPU (needs NVIDIA CUDA libraries)")):
            ttk.Radiobutton(row, text=label, value=value, variable=device,
                            command=lambda: ctl.set_pref("dictation_device", device.get())).pack(
                side="left", padx=(t.s(8), 0))
        if st.get("notice"):
            WrapLabel(box, text=st["notice"], style="Muted.TLabel").pack(fill="x")
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Label(row, text="Language").pack(side="left")
        langs = {"Detect automatically": "", "English": "en", "Persian (Farsi)": "fa", "French": "fr",
                 "German": "de", "Spanish": "es"}
        lang = ttk.Combobox(row, values=list(langs), state="readonly", width=22, font=t.fonts["label"])
        lang.set(next((k for k, v in langs.items() if v == ctl.pref("dictation_language")), "Detect automatically"))
        lang.pack(side="left", padx=(t.s(8), 0))
        lang.bind("<<ComboboxSelected>>", lambda e: ctl.set_pref("dictation_language", langs[lang.get()]))

    def _install_speech(self):
        try:
            self.ctl.install_speech_model()
        except RuntimeError as e:
            self.app.announce(str(e))
            return
        self.app.announce("Downloading the speech model. You can keep using the app.")
        self.app.pump()
        self.refresh()

    def _dot_section(self):
        t, ctl = self.theme, self.ctl
        from app import slack_dot
        box = self._section("Send to Dot")
        WrapLabel(box, style="Muted.TLabel", text=(
            "Optional. Ask for something in a chat (“put a study block on my calendar for Sunday”, "
            "“send this to Dot: …”): the local model notices the request, the answering model writes the "
            "message for Dot next to its answer, and the app posts exactly that text, as you, to your Slack DM "
            "with Dot right away. A card under the answer shows the text and whether Slack confirmed it. Never "
            "the conversation, contexts, goals or notes. Outbound only: Reflection doesn't read "
            "Slack. It needs a Slack user token (xoxp-…) from your own Slack app with the user scopes chat:write, "
            "im:write and users:read; the token is kept in Windows Credential Manager. See the README for the "
            "five setup steps.")).pack(fill="x")
        dest = ctl.dot_destination()
        if dest is not None:
            mode = "Automatic sending" if dest.mode == "auto" else \
                "Manual handoff only (the token can't post: add the chat:write user scope)"
            WrapLabel(box, style="TLabel", text=(
                f"Verified: {dest.dot_name} ({dest.dot_id}) in {dest.team_name} ({dest.team_id}). Your DM: "
                f"{dest.channel_id}. Sending as {dest.user_name} ({dest.user_id}). {mode}.")).pack(
                fill="x", pady=(t.s(6), 0))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Label(row, text="User OAuth Token").pack(side="left")
        token = ttk.Entry(row, show="•", width=40, font=t.fonts["label"])
        token.pack(side="left", padx=(t.s(8), 0))
        if dest is not None and ctl.dot_has_token():
            ttk.Label(row, text="(saved; paste a new one to replace it)", style="Muted.TLabel").pack(
                side="left", padx=(t.s(6), 0))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(6), 0))
        ttk.Label(row, text="Dot's name or member ID").pack(side="left")
        who = ttk.Entry(row, width=28, font=t.fonts["label"])
        who.insert(0, dest.dot_id if dest else slack_dot.DOT_NAME)
        who.pack(side="left", padx=(t.s(8), 0))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))

        def check():
            try:
                ctl.setup_dot(token.get(), who.get())
            except ValueError as e:
                self.dot_message = str(e)
                self.refresh()
                return
            token.delete(0, "end")
            self.dot_message = ""
            self.app.announce("Checking with Slack…")
            self.app.pump()

        ttk.Button(row, text="Check and save", style="Accent.TButton", command=check).pack(side="left")
        if dest is not None:
            ttk.Button(row, text="Open DM in Slack", style="Link.TButton",
                       command=lambda: self._open_dot()).pack(side="left", padx=(t.s(8), 0))
            ttk.Button(row, text="Remove", style="Link.TButton",
                       command=lambda: (ctl.forget_dot(), self.refresh())).pack(side="left", padx=(t.s(8), 0))
        if self.dot_message:
            WrapLabel(box, text=self.dot_message, style="TLabel").pack(fill="x", pady=(t.s(6), 0))

    def _phone_section(self):
        from app.phone_server import lan_addresses
        t, app = self.theme, self.app
        box = self._section("Phone access")
        WrapLabel(box, style="Muted.TLabel", text=(
            "Optional. Start the phone server to use your saved sessions from the Reflection phone app: open a "
            "session by name, keep talking and End session there. Everything stays on this computer; the phone "
            "only shows what it fetched and forgets it when the app closes. The phone must log in with the "
            "username and password below. Session-only chats aren't shown, and phone replies always come from "
            "the local model.")).pack(fill="x")
        WrapLabel(box, style="Muted.TLabel", text=(
            "The connection isn't encrypted: use it on your own Wi-Fi, or from elsewhere through an encrypted "
            "private network such as Tailscale. Don't forward the port on your router. Windows may ask whether "
            "to allow Reflection on private networks the first time; allow it.")).pack(fill="x", pady=(t.s(4), 0))
        account = app.phone_account()
        name = account.username()
        rows = []
        for label, show, value in (("Username", "", name or ""), ("Password", "•", ""), ("Repeat password", "•", "")):
            row = t.frame(box)
            row.pack(fill="x", pady=(t.s(6), 0))
            ttk.Label(row, text=label, width=16).pack(side="left")
            entry = ttk.Entry(row, show=show, width=32, font=t.fonts["label"])
            entry.insert(0, value)
            entry.pack(side="left", padx=(t.s(8), 0))
            rows.append(entry)
        user_e, pw_e, pw2_e = rows

        def save():
            if pw_e.get() != pw2_e.get():
                self.phone_message = "The two passwords don't match."
            else:
                try:
                    account.set(user_e.get(), pw_e.get())
                except (ValueError, OSError) as e:
                    self.phone_message = str(e)
                else:
                    self.phone_message = ""
                    if app.phone is not None:
                        app.phone.tokens.revoke_all()        # phones log in again with the new password
                    app.announce("Phone account saved")
            self.refresh()

        def remove():
            if messagebox.askyesno("Phone access", "Remove the phone account? The phone server stops and phones "
                                                   "can't log in until you create a new one.", parent=self.frame):
                app.stop_phone_server()
                account.clear()
                self.phone_message = ""
                self.refresh()

        def toggle():
            if app.phone is not None:
                app.stop_phone_server()
                app.announce("Phone server stopped")
            else:
                try:
                    app.start_phone_server()
                except ValueError as e:
                    self.phone_message = str(e)
                except OSError as e:
                    self.phone_message = f"The phone server couldn't start: {e.strerror or e}"
                else:
                    self.phone_message = ""
                    app.announce("Phone server running")
            self.refresh()

        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(8), 0))
        ttk.Button(row, text="Change account" if name else "Create account", command=save).pack(side="left")
        if name:
            ttk.Button(row, text="Remove account", style="Link.TButton", command=remove).pack(side="left",
                                                                                             padx=(t.s(8), 0))
        row = t.frame(box)
        row.pack(fill="x", pady=(t.s(12), 0))
        running = app.phone is not None
        btn = ttk.Button(row, text="Stop phone server" if running else "Start phone server",
                         style="Accent.TButton", command=toggle)
        btn.pack(side="left")
        if not name:
            btn.state(["disabled"])
        if running:
            urls = [f"http://{a}:{app.phone.port}" for a in lan_addresses()] or                    [f"http://<this computer's address>:{app.phone.port}"]
            text = ("Running. In the phone app, enter this address: " + "  or  ".join(urls) +
                    ". Stopping the server logs every phone out.")
        else:
            text = "Stopped." if name else "Create the account first."
        WrapLabel(row, text=text, style="TLabel" if running else "Muted.TLabel").pack(
            side="left", fill="x", expand=True, padx=(t.s(10), 0))
        if self.phone_message:
            WrapLabel(box, text=self.phone_message, style="TLabel").pack(fill="x", pady=(t.s(6), 0))

    def _open_dot(self):
        try:
            self.ctl.open_dot_conversation()
        except (ValueError, OSError) as e:
            self.app.announce(f"Slack couldn't be opened: {e}")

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
