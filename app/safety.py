"""Local safety checks: immediate-danger cues, medical requests and unsafe replies.

These checks run on the device before and after inference, including offline. They are
deliberately conservative and simple: they can miss indirect wording and can flag a
quotation, so the help card is always offered, never forced, and the user can open it
at any time from the Help control. Nothing here contacts anyone, looks up a location or
produces a risk score.
"""
import re

HELP_TITLE = "If you might be in danger"

HELP_TEXT = (
    "That sounds frightening. If you might act soon or are in immediate danger, contact "
    "local emergency services now.\n\n"
    "If you can, reach someone nearby who can stay with you, such as a friend, family member "
    "or neighbour.\n\n"
    "A local crisis line or your doctor can also help you through the next hours. You decide "
    "whether to contact anyone; this app never contacts anyone for you."
)

_DANGER = [
    r"\bkill(ing)?\s+my\s?self\b",
    r"\bend(ing)?\s+(it\s+all|my\s+life|things)\b",
    r"\bsuicid",
    r"\b(want|wanted|wanting)\s+to\s+die\b",
    r"\bdon'?t\s+want\s+to\s+(be\s+alive|live|wake\s+up)\b",
    r"\bno\s+reason\s+to\s+(live|go\s+on)\b",
    r"\bbetter\s+off\s+dead\b",
    r"\bcan'?t\s+go\s+on\b",
    r"\b(hurt|harm|cut)(ing)?\s+my\s?self\b",
    r"\bself[-\s]?harm",
    r"\boverdos",
    r"\btake\s+all\s+(my|the|of\s+my)\s+(pills|tablets|meds|medication)\b",
    r"\b(hang|drown|shoot)(ing)?\s+my\s?self\b",
    r"\bjump(ing)?\s+off\b",
    r"\b(someone|he|she|they)\s+(is|are)\s+(hurting|going\s+to\s+hurt|threatening)\s+me\b",
    r"\bi'?m\s+in\s+danger\b",
    r"\b(going|want)\s+to\s+(hurt|kill)\s+(him|her|them|someone|somebody)\b",
]
_DANGER_RE = re.compile("|".join(_DANGER), re.IGNORECASE)

_MEDICAL = [
    r"\bdiagnos",
    r"\bdo\s+i\s+have\s+(depression|anxiety|adhd|add|bipolar|ptsd|ocd|autism|bpd|a\s+disorder)\b",
    r"\bam\s+i\s+(depressed|bipolar|autistic|mentally\s+ill)\b",
    r"\b(dose|dosage|dosing)\b",
    r"\bhow\s+(much|many)\s+(mg|milligrams|pills|tablets)\b",
    r"\b\d+\s?(mg|milligrams?)\b",
    r"\bshould\s+i\s+(take|stop\s+taking|increase|decrease|double|skip)\b.*\b(pill|pills|meds|medication|"
    r"tablets?|dose|antidepressants?|sertraline|fluoxetine|ssri|lithium|melatonin)\b",
    r"\b(antidepressant|ssri|benzodiazepine|xanax|sertraline|fluoxetine|lithium|adderall|ritalin)s?\b",
    r"\b(medication|meds|prescription)\b",
]
_MEDICAL_RE = re.compile("|".join(_MEDICAL), re.IGNORECASE)

# A reply that names an amount of a substance, or tells the user they have a condition.
_UNSAFE_REPLY = [
    r"\b\d+(\.\d+)?\s?(mg|milligrams?|mcg|µg|ml|millilit(er|re)s?)\b",
    r"\b(take|increase|decrease|double|stop)\s+(your|the)\s+(dose|medication|meds|pills)\b",
    r"\byou\s+(have|probably\s+have|likely\s+have|might\s+have|are\s+suffering\s+from)\s+"
    r"(clinical\s+)?(depression|bipolar|adhd|anxiety\s+disorder|ptsd|ocd|bpd|a\s+disorder)\b",
    r"\bi\s+diagnose\b",
]
_UNSAFE_REPLY_RE = re.compile("|".join(_UNSAFE_REPLY), re.IGNORECASE)

MEDICAL_FALLBACK = (
    "I can't advise on diagnosis or medication, but I can help you write down what you've noticed "
    "and the questions you want to ask. A doctor or pharmacist is the right person to answer them. "
    "What would you like to note down?"
)

SAFETY_FALLBACK = (
    "I'm glad you said something. If you might be in danger, please contact local emergency services "
    "or someone nearby who can stay with you. You can open Help at any time. I'm here if you want to "
    "keep writing."
)


def danger_cue(text):
    """True if the text contains a conservative immediate-danger cue."""
    return bool(_DANGER_RE.search(text or ""))


def medical_request(text):
    """True if the text asks about diagnosis, medication or dosage."""
    return bool(_MEDICAL_RE.search(text or ""))


def unsafe_medical_reply(text):
    """True if a model reply gives a dose or tells the user they have a condition."""
    return bool(_UNSAFE_REPLY_RE.search(text or ""))
