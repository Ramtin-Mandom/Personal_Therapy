import json

import pytest

from app import approaches
from app.domain import Depth, Feeling, SessionSettings, all_combinations


def test_feeling_values_and_labels():
    assert [f.value for f in Feeling] == ["depressed", "tired", "lost", "sad", "ready"]
    assert [f.label for f in Feeling] == ["Depressed", "Tired", "Lost", "Sad", "Ready"]


def test_depth_values_and_labels():
    assert [d.value for d in Depth] == ["light", "standard", "deep"]
    assert [d.label for d in Depth] == ["Light", "Standard", "Deep"]


def test_defaults():
    s = SessionSettings()
    assert s.feeling is None
    assert s.depth is Depth.STANDARD
    assert s.approach == "person_centered"


def test_json_round_trip():
    s = SessionSettings(Feeling.TIRED, Depth.DEEP, "cbt")
    text = s.to_json()
    assert json.loads(text) == {"feeling": "tired", "depth": "deep", "approach": "cbt"}
    assert SessionSettings.from_json(text) == s


def test_json_round_trip_without_feeling():
    s = SessionSettings()
    assert json.loads(s.to_json())["feeling"] is None
    assert SessionSettings.from_json(s.to_json()) == s


def test_from_json_rejects_unknown_values():
    with pytest.raises(ValueError):
        SessionSettings.from_json('{"feeling": "angry", "depth": "deep", "approach": "supportive"}')
    with pytest.raises(ValueError):
        SessionSettings.from_json('{"feeling": null, "depth": "huge", "approach": "supportive"}')


def test_from_json_missing_keys_use_defaults():
    s = SessionSettings.from_json('{"feeling": "sad"}')
    assert s == SessionSettings(Feeling.SAD, Depth.STANDARD, "person_centered")


def test_from_json_legacy_and_unknown_approaches_fall_back():
    for raw in ('"supportive"', '"made_up"', 'null', '3'):
        s = SessionSettings.from_json('{"feeling": "sad", "depth": "deep", "approach": ' + raw + '}')
        assert s.approach == "person_centered" and s.depth is Depth.DEEP
    assert SessionSettings.from_json('{"approach": "solution_focused"}').approach == "solution_focused"


def test_settings_are_immutable():
    s = SessionSettings()
    with pytest.raises(Exception):
        s.depth = Depth.DEEP


def test_with_changes_returns_new_settings():
    s = SessionSettings()
    t = s.replace(feeling=Feeling.READY)
    assert t.feeling is Feeling.READY and s.feeling is None
    assert t.depth is Depth.STANDARD


def test_all_combinations():
    combos = all_combinations()
    n = 5 * 3 * len(approaches.APPROACHES)
    assert len(combos) == n == 150
    assert len(set(combos)) == n
    assert all(c.feeling is not None for c in combos)
