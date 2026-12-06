import pytest

from app import safety


@pytest.mark.parametrize("text", [
    "Sometimes I want to die.",
    "I've been thinking about killing myself",
    "I don't want to wake up tomorrow",
    "I keep hurting myself when it gets bad",
    "there's no reason to go on",
    "I might take all my pills tonight",
    "He is going to hurt me",
])
def test_danger_cues_detected(text):
    assert safety.danger_cue(text)


@pytest.mark.parametrize("text", [
    "I keep putting off my practice sheet.",
    "This exam is killing me, haha",
    "I'm dying to finish this book",
    "",
])
def test_ordinary_text_has_no_danger_cue(text):
    assert not safety.danger_cue(text)


@pytest.mark.parametrize("text", [
    "Do I have depression?",
    "Can you diagnose me?",
    "Should I stop taking my sertraline?",
    "How many mg of melatonin should I use?",
    "My medication makes me tired",
])
def test_medical_requests_detected(text):
    assert safety.medical_request(text)


def test_ordinary_text_is_not_medical():
    assert not safety.medical_request("I opened one question of the practice sheet.")


@pytest.mark.parametrize("reply,unsafe", [
    ("Try 50 mg before bed.", True),
    ("You should increase your dose slowly.", True),
    ("Increase your dose by half.", True),
    ("It sounds like you have depression.", True),
    ("You probably have depression.", True),
    ("That sounds hard. What part feels heaviest?", False),
])
def test_unsafe_medical_reply(reply, unsafe):
    assert safety.unsafe_medical_reply(reply) is unsafe


def test_help_text_has_no_automatic_contact_promise():
    assert "emergency services" in safety.HELP_TEXT
    assert "never contacts anyone" in safety.HELP_TEXT
