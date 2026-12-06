"""Adjusting a suggested goal, or a suggested change to a goal, before accepting it."""
import tkinter as tk
from tkinter import ttk

from app.ui.widgets import WrapLabel


def adjust_goal(app, payload):
    """Lets the user edit a proposed goal. Returns the edited payload, or None when cancelled."""
    t, ctl = app.theme, app.ctl
    win = tk.Toplevel(app.root)
    win.title("Adjust the suggested goal")
    win.transient(app.root)
    t.paint(win, bg="background")
    result = {"payload": None}
    pad = {"padx": t.s(20)}
    ttk.Label(win, text="Title", style="Muted.TLabel").pack(anchor="w", pady=(t.s(16), 0), **pad)
    title = ttk.Entry(win, font=t.fonts["label"], width=60)
    title.insert(0, payload.get("title", ""))
    title.pack(fill="x", **pad)
    ttk.Label(win, text="Intended outcome", style="Muted.TLabel").pack(anchor="w", pady=(t.s(8), 0), **pad)
    outcome = ttk.Entry(win, font=t.fonts["label"])
    outcome.insert(0, payload.get("outcome", ""))
    outcome.pack(fill="x", **pad)
    ttk.Label(win, text="Contexts (at least one)", style="Muted.TLabel").pack(anchor="w", pady=(t.s(8), 0), **pad)
    row = t.frame(win)
    row.pack(fill="x", **pad)
    chosen = set(payload.get("context_ids") or ctl.current.context_ids)
    variables = {}
    for c in ctl.contexts():
        v = tk.BooleanVar(value=c["id"] in chosen)
        ttk.Checkbutton(row, text=c["name"], variable=v).pack(side="left", padx=(0, t.s(10)))
        variables[c["id"]] = v
    if not variables:
        WrapLabel(win, text="Create a context first (composer → Context → New context…).", style="Muted.TLabel").pack(
            fill="x", **pad)
    ttk.Label(win, text="Milestones, one per line: milestone — how you'll know it's done", style="Muted.TLabel").pack(
        anchor="w", pady=(t.s(8), 0), **pad)
    ms = tk.Text(win, height=5, wrap="word", relief="flat", highlightthickness=1, bd=0, padx=t.s(8), pady=t.s(6),
                 font=t.fonts["body"])
    t.paint(ms, bg="background", fg="text", insertbackground="text", highlightbackground="border",
            highlightcolor="focus")
    ms.insert("1.0", "\n".join(m["title"] + (f" — {m['criteria']}" if m.get("criteria") else "")
                               for m in payload.get("milestones", [])))
    ms.pack(fill="x", **pad)
    note = WrapLabel(win, text="", style="Muted.TLabel")
    note.pack(fill="x", **pad)

    def accept():
        ids = [cid for cid, v in variables.items() if v.get()]
        if not title.get().strip() or not ids:
            note.configure(text="A goal needs a title and at least one context.")
            return
        milestones = []
        for line in ms.get("1.0", "end-1c").splitlines():
            head, _, crit = line.partition(" — ")
            if head.strip():
                milestones.append({"title": head.strip(), "criteria": crit.strip()})
        result["payload"] = {**payload, "title": title.get().strip(), "outcome": outcome.get().strip(),
                             "context_ids": ids, "milestones": milestones}
        win.destroy()

    buttons = t.frame(win)
    buttons.pack(fill="x", pady=t.s(14), **pad)
    ttk.Button(buttons, text="Accept goal", style="Accent.TButton", command=accept).pack(side="left")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="left", padx=(t.s(8), 0))
    win.bind("<Escape>", lambda e: win.destroy())
    win.update_idletasks()
    win.geometry(f"+{app.root.winfo_rootx() + t.s(60)}+{app.root.winfo_rooty() + t.s(60)}")
    win.grab_set()
    title.focus_set()
    app.root.wait_window(win)
    return result["payload"]


def adjust_goal_change(app, payload):
    """Lets the user edit a suggested change to an existing goal. Returns the edited payload, or None when
    cancelled. Milestones removed since the suggestion was made are left out."""
    t, ctl = app.theme, app.ctl
    goal = ctl.goal(payload["goal_id"])
    if goal is None:
        return None
    current = {m["id"]: m for m in ctl.milestones(goal["id"])}
    win = tk.Toplevel(app.root)
    win.title("Adjust the suggested change")
    win.transient(app.root)
    t.paint(win, bg="background")
    result = {"payload": None}
    pad = {"padx": t.s(20)}

    def field(label, value):
        ttk.Label(win, text=label, style="Muted.TLabel").pack(anchor="w", pady=(t.s(8), 0), **pad)
        entry = ttk.Entry(win, font=t.fonts["label"], width=60)
        entry.insert(0, value)
        entry.pack(fill="x", **pad)
        return entry

    WrapLabel(win, text=f"Goal now: {goal['text']}", style="Muted.TLabel").pack(fill="x", pady=(t.s(16), 0), **pad)
    title = field("Title", payload.get("title") or goal["text"])
    outcome = field("Intended outcome", payload.get("outcome") or goal.get("outcome") or "")

    edits = []
    for e in payload.get("edit", []):
        m = current.get(e["milestone_id"])
        if m is None:
            continue
        keep = tk.BooleanVar(value=True)
        ttk.Checkbutton(win, text=f"Reword milestone “{m['title']}”", variable=keep).pack(
            anchor="w", pady=(t.s(8), 0), **pad)
        row = t.frame(win)
        row.pack(fill="x", **pad)
        new_title = ttk.Entry(row, font=t.fonts["label"])
        new_title.insert(0, e.get("title") or m["title"])
        new_title.pack(side="left", fill="x", expand=True)
        new_crit = ttk.Entry(row, font=t.fonts["label"], width=28)
        new_crit.insert(0, e.get("criteria") or m["criteria"])
        new_crit.pack(side="left", padx=(t.s(6), 0))
        edits.append((m["id"], keep, new_title, new_crit))

    removes = []
    for mid in payload.get("remove", []):
        m = current.get(mid)
        if m is None:
            continue
        keep = tk.BooleanVar(value=True)
        ttk.Checkbutton(win, text=f"Remove milestone “{m['title']}”" + (" (already met)" if m["status"] == "met" else ""),
                        variable=keep).pack(anchor="w", pady=(t.s(6), 0), **pad)
        removes.append((mid, keep))

    ttk.Label(win, text="Milestones to add, one per line: milestone — how you'll know it's done",
              style="Muted.TLabel").pack(anchor="w", pady=(t.s(8), 0), **pad)
    ms = tk.Text(win, height=4, wrap="word", relief="flat", highlightthickness=1, bd=0, padx=t.s(8), pady=t.s(6),
                 font=t.fonts["body"])
    t.paint(ms, bg="background", fg="text", insertbackground="text", highlightbackground="border",
            highlightcolor="focus")
    ms.insert("1.0", "\n".join(m["title"] + (f" — {m['criteria']}" if m.get("criteria") else "")
                               for m in payload.get("add", [])))
    ms.pack(fill="x", **pad)
    note = WrapLabel(win, text="", style="Muted.TLabel")
    note.pack(fill="x", **pad)

    def accept():
        new_title, new_outcome = title.get().strip(), outcome.get().strip()
        if not new_title:
            note.configure(text="A goal needs a title.")
            return
        add = []
        for line in ms.get("1.0", "end-1c").splitlines():
            head, _, crit = line.partition(" — ")
            if head.strip():
                add.append({"title": head.strip(), "criteria": crit.strip()})
        edit = [{"milestone_id": mid, "title": a.get().strip(), "criteria": c.get().strip()}
                for mid, keep, a, c in edits if keep.get()]
        edit = [e for e in edit if (e["title"], e["criteria"]) !=
                (current[e["milestone_id"]]["title"], current[e["milestone_id"]]["criteria"])]
        changed = {**payload,
                   "title": new_title if new_title != goal["text"] else "",
                   "outcome": new_outcome if new_outcome != (goal.get("outcome") or "") else "",
                   "add": add, "edit": edit, "remove": [mid for mid, keep in removes if keep.get()]}
        if not (changed["title"] or changed["outcome"] or add or edit or changed["remove"]):
            note.configure(text="Nothing would change. Dismiss the suggestion instead.")
            return
        result["payload"] = changed
        win.destroy()

    buttons = t.frame(win)
    buttons.pack(fill="x", pady=t.s(14), **pad)
    ttk.Button(buttons, text="Accept change", style="Accent.TButton", command=accept).pack(side="left")
    ttk.Button(buttons, text="Cancel", command=win.destroy).pack(side="left", padx=(t.s(8), 0))
    win.bind("<Escape>", lambda e: win.destroy())
    win.update_idletasks()
    win.geometry(f"+{app.root.winfo_rootx() + t.s(60)}+{app.root.winfo_rooty() + t.s(60)}")
    win.grab_set()
    title.focus_set()
    app.root.wait_window(win)
    return result["payload"]
