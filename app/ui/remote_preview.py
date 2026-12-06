"""The outbound review sheet for remote-assisted chat, and the read-only view of what was sent."""
import tkinter as tk
from tkinter import ttk

from app import providers, remote_request
from app.ui.widgets import ScrollPage, WrapLabel

WARNING = ("Names and other identifying details were replaced on this computer, but redaction can miss things. Read "
           "it before sending, and edit or remove anything you don't want to share. What you send becomes part of "
           "this session's conversation with the provider: removing a context or tag later does not take back what "
           "earlier turns already sent.")


def _dialog(app, title):
    t = app.theme
    win = tk.Toplevel(app.root)
    win.title(title)
    win.transient(app.root)
    t.paint(win, bg="background")
    w = min(t.s(760), app.root.winfo_width() - t.s(40))
    h = min(t.s(680), app.root.winfo_height() - t.s(40))
    win.geometry(f"{max(w, 420)}x{max(h, 360)}+{app.root.winfo_rootx() + t.s(20)}+{app.root.winfo_rooty() + t.s(20)}")
    return win


def _text(t, parent, value, height, editable=True):
    box = tk.Text(parent, height=height, wrap="word", relief="flat", highlightthickness=1, bd=0, padx=t.s(8),
                  pady=t.s(6), font=t.fonts["body"], undo=True)
    t.paint(box, bg="background", fg="text", insertbackground="text", highlightbackground="border",
            highlightcolor="focus", selectbackground="accent", selectforeground="background")
    box.insert("1.0", value)
    if not editable:
        box.configure(state="disabled")
    return box


def review(app, request, provider_id):
    """Shows the prepared request. Returns the approved (possibly edited or reduced) request, or None."""
    t = app.theme
    spec = providers.spec(provider_id)
    win = _dialog(app, "Review what will be sent")
    result = {"request": None}
    buttons = t.frame(win)
    buttons.pack(side="bottom", fill="x", padx=t.s(20), pady=t.s(12))
    page = ScrollPage(win, t, max_width=t.s(740))
    page.outer.pack(fill="both", expand=True)
    body = page.body
    pad = {"padx": t.s(20)}
    ttk.Label(body, text="Review what will be sent", style="Title.TLabel").pack(anchor="w", pady=(t.s(14), 0), **pad)
    WrapLabel(body, text=f"To: {spec.vendor} · {spec.label.split(' · ')[0]} (model {spec.model}, {spec.effort} effort)",
              style="Heading.TLabel").pack(fill="x", pady=(t.s(6), 0), **pad)
    WrapLabel(body, text=spec.handling, style="Muted.TLabel").pack(fill="x", **pad)
    warn = t.frame(body, "panel")
    warn.pack(fill="x", pady=t.s(10), **pad)
    WrapLabel(warn, text=WARNING, style="Panel.TLabel").pack(fill="x", padx=t.s(12), pady=t.s(10))

    removed, boxes = set(), {}
    frames = {}
    for s in request.sections:
        f = t.frame(body)
        f.pack(fill="x", pady=(t.s(8), 0), **pad)
        frames[s.key] = f
        head = t.frame(f)
        head.pack(fill="x")
        title = {"settings": "Session settings (from the app)", "app": "Your request, as the app passes it on"}.get(
            s.key, s.title[0].upper() + s.title[1:])
        ttk.Label(head, text=title, style="Heading.TLabel").pack(side="left")
        if s.removable:
            def remove(key=s.key, frame=f):
                removed.add(key)
                frame.pack_forget()
            ttk.Button(head, text="Remove", style="Link.TButton", command=remove).pack(side="right")
        lines = s.text.count("\n") + 1 + len(s.text) // 90
        box = _text(t, f, s.text, min(max(lines, 2), 10), editable=s.editable)
        box.pack(fill="x", pady=(t.s(2), 0))
        boxes[s.key] = box
    ttk.Label(body, text="App instructions sent with every request", style="Heading.TLabel").pack(
        anchor="w", pady=(t.s(14), 0), **pad)
    _text(t, body, remote_request.HEADER, 8, editable=False).pack(fill="x", pady=(t.s(2), t.s(16)), **pad)

    def approve():
        req = request
        for key in removed:
            req = req.without(key)
        for key, box in boxes.items():
            s = request.section(key)
            if key not in removed and s.editable:
                text = box.get("1.0", "end-1c").strip()
                if text != s.text:
                    req = req.with_edit(key, text)
        if not req.section("message").text.strip():
            app.announce("The message to send is empty.")
            return
        result["request"] = req
        win.destroy()

    send = ttk.Button(buttons, text=f"Send to {spec.label.split(' · ')[0]}", style="Accent.TButton", command=approve)
    send.pack(side="right")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="right", padx=(0, t.s(8)))
    WrapLabel(buttons, text="Nothing has been sent yet.", style="Muted.TLabel").pack(side="left", fill="x",
                                                                                      expand=True)
    win.bind("<Escape>", lambda e: win.destroy())
    win.grab_set()
    send.focus_set()
    app.root.wait_window(win)
    return result["request"]


def show_sent(app, outbound):
    """Read-only view of the exact request a remote turn sent (or tried to send)."""
    t = app.theme
    spec = providers.spec(outbound.get("provider"))
    win = _dialog(app, "What was sent")
    ttk.Button(win, text="Close", command=win.destroy).pack(side="bottom", anchor="e", padx=t.s(20), pady=t.s(12))
    head = f"Sent to {spec.vendor} · {spec.label}" if spec else "Sent to a remote provider"
    ttk.Label(win, text=head, style="Heading.TLabel").pack(anchor="w", padx=t.s(20), pady=(t.s(14), t.s(4)))
    WrapLabel(win, text="This is the redacted request exactly as it left this computer, followed by the app's "
                        "instructions. Your original words stay here.", style="Muted.TLabel").pack(fill="x",
                                                                                                 padx=t.s(20))
    text = outbound["request"] + "\n\n— App instructions —\n" + remote_request.HEADER
    box = _text(t, win, text, 20, editable=False)
    box.pack(fill="both", expand=True, padx=t.s(20), pady=t.s(8))
    win.bind("<Escape>", lambda e: win.destroy())
    win.grab_set()
    app.root.wait_window(win)
