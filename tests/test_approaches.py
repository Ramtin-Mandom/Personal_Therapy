import re

import pytest

from app import approaches

EXPECTED_IDS = ["person_centered", "cbt", "act", "solution_focused", "behavioral_activation",
                "motivational_interviewing", "narrative", "dbt_skills", "existential", "psychodynamic_informed"]


def test_registry_ids_are_stable_and_ordered():
    assert [a.id for a in approaches.APPROACHES] == EXPECTED_IDS


def test_default_is_talk_it_through():
    assert approaches.DEFAULT_ID == "person_centered"
    assert approaches.resolve(approaches.DEFAULT_ID).label == "Talk it through"


def test_settings_labels_match_the_spec():
    labels = {a.id: a.label for a in approaches.APPROACHES}
    assert labels == {
        "person_centered": "Talk it through", "cbt": "Examine a thought", "act": "Reconnect with what matters",
        "solution_focused": "Find a next step", "behavioral_activation": "Try a small activity",
        "motivational_interviewing": "Think through a change", "narrative": "Explore your story",
        "dbt_skills": "Practice a skill", "existential": "Explore meaning and choices",
        "psychodynamic_informed": "Notice recurring patterns",
    }


def test_every_entry_is_complete_and_unique():
    seen_labels = set()
    for a in approaches.APPROACHES:
        assert re.fullmatch(r"[a-z][a-z_]*", a.id)
        for field in (a.label, a.term, a.description, a.instruction):
            assert field.strip() == field and field
        assert a.label not in seen_labels
        seen_labels.add(a.label)
        assert len(a.description) <= 110, a.id
        assert len(a.instruction) <= 600, a.id
        assert "\n" not in a.description


def test_instructions_keep_exercises_optional_and_user_led():
    text = {a.id: a.instruction.lower() for a in approaches.APPROACHES}
    assert "ask before" in text["person_centered"]
    assert "with permission" in text["dbt_skills"]
    assert "respect their decision" in text["motivational_interviewing"]
    assert "as questions" in text["psychodynamic_informed"]
    assert "hidden motives" in text["psychodynamic_informed"]


def test_behavioral_activation_does_not_promise_scheduling():
    # Schedule Maxing writes are not available, so the prompt must not offer to put anything on a calendar.
    text = approaches.resolve("behavioral_activation").instruction.lower()
    assert "do not say" in text and "calendar" in text


def test_get_and_is_known():
    assert approaches.get("cbt").label == "Examine a thought"
    assert approaches.get("nope") is None
    assert approaches.is_known("act") and not approaches.is_known("ACT") and not approaches.is_known(None)


@pytest.mark.parametrize("value", [None, "", "supportive", "unknown_style", "CBT", 7])
def test_unknown_or_legacy_ids_fall_back_to_talk_it_through(value):
    assert approaches.resolve(value).id == "person_centered"


def test_legacy_solution_focused_id_still_resolves_to_itself():
    assert approaches.resolve("solution_focused").label == "Find a next step"
