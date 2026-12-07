"""Small shared widgets: a scrolling page body, wrapped labels and a mouse-button probe."""
import sys
import tkinter as tk
from tkinter import ttk


def mouse_button_held():
    """True while the left mouse button is physically down (Windows only; False elsewhere).
    Used to postpone page layout until a window-edge drag is released (EM_improvement.md #5)."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
    except (OSError, AttributeError):
        return False


class ScrollPage:
    """A canvas holding one classic frame, with a themed vertical scrollbar. Put content in `.body`."""

    def __init__(self, parent, theme, role="background", max_width=None):
        self.theme = theme
        self.max_width = max_width
        self.outer = theme.frame(parent, role)
        self.canvas = tk.Canvas(self.outer, highlightthickness=0, bd=0)
        theme.paint(self.canvas, bg=role)
        self.bar = ttk.Scrollbar(self.outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.body = theme.frame(self.canvas, role)
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", self._on_body)
        self.canvas.bind("<Configure>", self._on_canvas)
        self._bar_shown = False
        for w in (self.canvas, self.body):
            w.bind("<Enter>", lambda e: self._bind_wheel(True))
            w.bind("<Leave>", lambda e: self._bind_wheel(False))

    def _on_scroll(self, first, last):
        self.bar.set(first, last)
        need = not (float(first) <= 0.0 and float(last) >= 1.0)
        if need != self._bar_shown:
            self._bar_shown = need
            if need:
                self.bar.pack(side="right", fill="y", before=self.canvas)
            else:
                self.bar.pack_forget()

    def _on_body(self, _event):
        self.canvas.configure(scrollregion=(0, 0, self.body.winfo_reqwidth(), self.body.winfo_reqheight()))

    def _on_canvas(self, event):
        width = event.width
        x = 0
        if self.max_width and width > self.max_width:
            x = (width - self.max_width) // 2
            width = self.max_width
        self.canvas.coords(self._win, x, 0)
        self.canvas.itemconfigure(self._win, width=width)

    def _bind_wheel(self, on):
        if on:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
        else:
            self.canvas.unbind_all("<MouseWheel>")

    def _wheel(self, event):
        if self._bar_shown:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def to_top(self):
        self.canvas.yview_moveto(0)


class WrapLabel(ttk.Label):
    """A label that wraps to its current width."""

    def __init__(self, parent, **kw):
        super().__init__(parent, **kw)
        self._last = 0
        self.bind("<Configure>", self._wrap)

    def _wrap(self, event):
        if abs(event.width - self._last) > 4:
            self._last = event.width
            self.configure(wraplength=max(40, event.width - 4))


class Tooltip:
    """Shows a widget's text in a small popup while the pointer rests on it (for icon-only buttons, whose
    text stays their accessible name). `text` is read when shown, so it follows state changes."""

    def __init__(self, widget, text=None, delay=500):
        self.widget, self.text, self.delay = widget, text, delay
        self._job = self._tip = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None):
        self._hide()
        self._job = self.widget.after(self.delay, self._show)

    def _show(self):
        self._job = None
        text = self.text() if callable(self.text) else (self.text or str(self.widget.cget("text")))
        if not text or not self.widget.winfo_ismapped():
            return
        self._tip = tk.Toplevel(self.widget)
        self._tip.wm_overrideredirect(True)
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self._tip.wm_geometry(f"+{x}+{y}")
        ttk.Label(self._tip, text=text, relief="solid", borderwidth=1, padding=(6, 3)).pack()

    def _hide(self, _event=None):
        if self._job:
            self.widget.after_cancel(self._job)
            self._job = None
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


def clear(frame):
    for child in frame.winfo_children():
        child.destroy()
