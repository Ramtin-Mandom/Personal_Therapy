import pytest

from app.ui.layout import composer_lines, drawer_width, panel_modes


@pytest.mark.parametrize("width,expected", [
    (1280, ("docked", "docked")),
    (1120, ("docked", "docked")),
    (1119, ("docked", "drawer")),
    (960, ("docked", "drawer")),
    (800, ("docked", "drawer")),
    (799, ("drawer", "drawer")),
    (600, ("drawer", "drawer")),
])
def test_panel_modes_by_width(width, expected):
    assert panel_modes(width) == expected


def test_hidden_preference_only_applies_when_docked():
    assert panel_modes(1280, sessions_hidden=True) == ("hidden", "docked")
    assert panel_modes(1280, progress_hidden=True) == ("docked", "hidden")
    assert panel_modes(900, progress_hidden=True) == ("docked", "drawer")
    assert panel_modes(600, sessions_hidden=True, progress_hidden=True) == ("drawer", "drawer")


def test_drawer_width():
    assert drawer_width(224, 1000) == 224
    assert drawer_width(232, 200) == 168
    assert drawer_width(232, 20) == 0


@pytest.mark.parametrize("text_lines,available,line_px,expected", [
    (1, 600, 26, 2),
    (3, 600, 26, 3),
    (10, 900, 26, 6),
    (10, 300, 26, 3),
    (10, 100, 26, 2),
    (0, 600, 26, 2),
])
def test_composer_lines(text_lines, available, line_px, expected):
    assert composer_lines(text_lines, available, line_px) == expected
