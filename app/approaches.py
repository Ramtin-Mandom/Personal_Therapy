"""Guided reflection approaches: the one built-in registry.

Settings (the default), Session options (the per-session override) and prompt assembly all read
this list. Sessions, turn snapshots and preferences store only the stable `id`; the label, term,
description and instruction are looked up when the screen is drawn or a reply is requested, so
editing their wording here changes every future reply without touching saved data.

To add an approach, append one `ReflectionApproach` to `APPROACHES` and extend
`tests/test_approaches.py`. Never rename or reuse an `id`: saved sessions refer to it. An ID that
is missing from this list (including the 0.1.0 value "supportive") falls back to `DEFAULT_ID`.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class ReflectionApproach:
    id: str            # stable, stored in prefs, sessions and turn snapshots
    label: str         # plain-language name shown in menus
    term: str          # the psychology term, shown as a secondary label
    description: str   # one short line for Settings, in the second person
    instruction: str   # guidance added to the app-controlled prompt for every reply


APPROACHES = (
    ReflectionApproach(
        "person_centered", "Talk it through", "Person-centered",
        "You lead. It reflects back what you say and asks open questions.",
        "Reflect what the user expresses and ask an open question when helpful. Let them lead. Ask before "
        "switching to advice or exercises."),
    ReflectionApproach(
        "cbt", "Examine a thought", "CBT-informed",
        "Look at one thought from a specific moment and find a balanced view in your own words.",
        "Work from a specific situation. Help the user identify the thought that came up, explore what supports "
        "it or complicates it, and consider a balanced interpretation in their own words."),
    ReflectionApproach(
        "act", "Reconnect with what matters", "ACT-informed",
        "Notice a hard thought or feeling, name what matters, and choose a small step anyway.",
        "Help the user notice a difficult thought or feeling, identify a value that matters in this situation, "
        "and consider a small action they could take while the feeling is still present."),
    ReflectionApproach(
        "solution_focused", "Find a next step", "Solution-focused",
        "Picture a slightly better outcome and find what already worked a little.",
        "Ask what a slightly better outcome would look like, explore a time when things went a little better, "
        "and help the user identify one part they could repeat."),
    ReflectionApproach(
        "behavioral_activation", "Try a small activity", "Behavioral activation",
        "Choose one manageable, meaningful activity and when it could fit.",
        "Help the user choose a manageable, meaningful activity, decide when it fits, and reflect later on how "
        "it went. Do not say the activity will be added to a calendar or scheduler; the user decides whether "
        "and where to note it."),
    ReflectionApproach(
        "motivational_interviewing", "Think through a change", "Motivational interviewing",
        "Weigh both sides of a change and hear your own reasons. The decision stays yours.",
        "Reflect both sides of the user's ambivalence. Draw out their own reasons for change and offer planning "
        "if they express readiness. Respect their decision about whether to act."),
    ReflectionApproach(
        "narrative", "Explore your story", "Narrative",
        "Look at the story a problem tells about you, and the moments it fit less well.",
        "Explore how a problem has shaped the user's story about themselves. Ask about moments when that story "
        "fit less well. Let the user name the pattern and decide what it means."),
    ReflectionApproach(
        "dbt_skills", "Practice a skill", "DBT-informed skills",
        "Try one short skill for distress, naming an emotion, or asking clearly. Only if you want to.",
        "With permission, offer one short DBT-informed skill for handling distress, recognizing an emotion, or "
        "practicing a clear request or boundary. Keep it focused on the skill at hand."),
    ReflectionApproach(
        "existential", "Explore meaning and choices", "Existential",
        "Reflect on meaning, uncertainty and the choices within your control.",
        "Help the user reflect on meaning, uncertainty, responsibility, or choices. Ask what feels meaningful or "
        "within their control in this situation."),
    ReflectionApproach(
        "psychodynamic_informed", "Notice recurring patterns", "Psychodynamic-informed",
        "Explore feelings or relationship patterns you recognize, framed as questions.",
        "Invite the user to explore recurring feelings or relationship patterns they recognize. Frame possible "
        "connections as questions. Avoid inferring hidden motives or presenting an interpretation as "
        "established fact."),
)

DEFAULT_ID = "person_centered"

_BY_ID = {a.id: a for a in APPROACHES}


def get(approach_id):
    """The approach with this ID, or None."""
    return _BY_ID.get(approach_id) if isinstance(approach_id, str) else None


def is_known(approach_id):
    return get(approach_id) is not None


def resolve(approach_id):
    """The approach with this ID; any missing, legacy or unknown ID gives Talk it through."""
    return get(approach_id) or _BY_ID[DEFAULT_ID]
