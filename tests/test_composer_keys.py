"""Composer keys: Enter sends, Shift+Enter or Ctrl+Shift+Enter starts a new line. Needs a Tk display; skipped
without one. Temporary storage, no model calls."""
import tkinter as tk

import pytest

from app.controller import Controller


class NoModel:
    def list_models(self):
        return []

    def chat(self, *a, **kw):
        raise AssertionError("no model call expected")


@pytest.fixture
def page(tmp_path):
    from app.ui.app_window import AppWindow
    error = None
    for _ in range(3):              # creating many Tk roots quickly on Windows occasionally fails once
        try:
            root = tk.Tk()
            break
        except tk.TclError as e:
            error = e
    else:
        pytest.skip(f"no display for Tk: {error}")
    root.withdraw()
    ctl = Controller(str(tmp_path), client=NoModel())
    app = AppWindow(root, ctl)
    conv = app.conversation
    conv.sent = []
    conv.send_or_stop = lambda: conv.sent.append(conv.input.get("1.0", "end-1c"))
    yield conv
    ctl.shutdown()
    root.destroy()


def handler(widget, key):
    """The Python method a key sequence is bound to on this widget (Tk keeps it in the binding script)."""
    script = widget.bind(key)
    return next((name for name in ("_enter_send", "_new_line") if name in script), script)


@pytest.mark.parametrize("key", ["<Return>", "<KP_Enter>", "<Control-Return>", "<Control-KP_Enter>"])
def test_enter_is_bound_to_send(page, key):
    assert handler(page.input, key) == "_enter_send"


@pytest.mark.parametrize("key", ["<Shift-Return>", "<Shift-KP_Enter>", "<Control-Shift-Return>",
                                 "<Control-Shift-KP_Enter>"])
def test_shift_enter_is_bound_to_a_new_line(page, key):
    assert handler(page.input, key) == "_new_line"


def test_enter_sends_and_stops_the_default_newline(page):
    page.input.insert("1.0", "Hello")
    assert page._enter_send(None) == "break"
    assert page.sent == ["Hello"] and page.input.get("1.0", "end-1c") == "Hello"


def test_new_line_inserts_at_the_cursor_and_does_not_send(page):
    page.input.insert("1.0", "Hello")
    page.input.mark_set("insert", "end-1c")
    assert page._new_line(None) == "break"
    page.input.insert("insert", "there")
    assert page.sent == [] and page.input.get("1.0", "end-1c") == "Hello\nthere"


def test_new_line_replaces_a_selection(page):
    page.input.insert("1.0", "Hello there")
    page.input.tag_add("sel", "1.5", "1.6")
    page.input.mark_set("insert", "1.5")
    page._new_line(None)
    assert page.input.get("1.0", "end-1c") == "Hello\nthere"


def test_enter_does_not_stop_a_reply_in_progress(page):
    page.ctl.current.id = "s"
    page.ctl.pending = ("s", "t", None)
    page.input.insert("1.0", "More")
    page._enter_send(None)
    page.ctl.pending = None
    page.ctl.current.id = None
    assert page.sent == []
