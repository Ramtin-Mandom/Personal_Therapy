import pytest

from app.ui.palette import DARK, LIGHT, ROLES, contrast_ratio, palette, resolve_theme


def test_roles_and_values():
    assert ROLES == ("background", "panel", "text", "muted", "border", "accent", "focus", "paper")
    assert LIGHT["background"] == "#FCFEFE" and DARK["background"] == "#102426"
    assert LIGHT["accent"] == "#00676B" and DARK["accent"] == "#84DFDB"
    assert LIGHT["paper"] == "#D7EDEC" and DARK["paper"] == "#386668"
    assert set(LIGHT) == set(ROLES) == set(DARK)


def test_palette_returns_copy():
    p = palette("light")
    p["text"] = "#000000"
    assert LIGHT["text"] == "#173638"
    assert palette("dark") == DARK


def test_palette_rejects_unknown():
    with pytest.raises(ValueError):
        palette("sepia")


@pytest.mark.parametrize("pref,system_light,expected", [
    ("light", False, "light"), ("dark", True, "dark"),
    ("system", True, "light"), ("system", False, "dark"),
])
def test_resolve_theme(pref, system_light, expected):
    assert resolve_theme(pref, system_light) == expected


def test_resolve_theme_unknown_defaults_to_light():
    assert resolve_theme("weird", False) == "light"


def test_contrast_ratio_matches_documented_values():
    assert contrast_ratio("#000000", "#FFFFFF") == pytest.approx(21.0, abs=0.01)
    assert contrast_ratio("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    assert contrast_ratio(LIGHT["muted"], LIGHT["panel"]) == pytest.approx(5.80, abs=0.02)
    assert contrast_ratio(DARK["muted"], DARK["panel"]) == pytest.approx(7.35, abs=0.02)
    assert contrast_ratio("#fff", "#000") == pytest.approx(21.0, abs=0.01)
