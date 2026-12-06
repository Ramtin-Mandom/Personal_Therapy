"""Theme styles that must stay visible in both palettes. Needs a Tk display; skipped without one."""
import tkinter as tk

import pytest

from app.ui.theme import Theme


@pytest.fixture
def root():
    error = None
    for _ in range(3):              # creating many Tk roots quickly on Windows occasionally fails once
        try:
            r = tk.Tk()
            break
        except tk.TclError as e:
            error = e
    else:
        pytest.skip(f"no display for Tk: {error}")
    r.withdraw()
    yield r
    r.destroy()


@pytest.mark.parametrize("preference", ["light", "dark"])
@pytest.mark.parametrize("style", ["TRadiobutton", "Panel.TRadiobutton", "TCheckbutton", "Panel.TCheckbutton"])
def test_selection_mark_uses_a_visible_theme_colour(root, preference, style):
    # clam draws the radio dot and check mark with indicatorforeground (black by default), which vanished
    # on the dark background.
    t = Theme(root, preference)
    fg = t.style.lookup(style, "indicatorforeground").lower()
    bg = t.style.lookup(style, "indicatorbackground").lower()
    assert fg == t.c["accent"].lower()
    assert fg != bg


def test_switching_theme_updates_the_selection_mark(root):
    t = Theme(root, "light")
    t.set_preference("dark")
    assert t.style.lookup("TRadiobutton", "indicatorforeground").lower() == t.c["accent"].lower()
