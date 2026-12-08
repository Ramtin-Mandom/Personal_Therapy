"""Yapping mode: talking about educational, political and historical topics for fun.

A session's mode is chosen before its first message and fixed after that: formal (reflection, the default and
every session from before modes existed) or yapping. A yapping session has a style instead of a guided
reflection approach (Debate, Learn or Explore), uses the local model only, takes the user's selected contexts
as optional background, and is never routed: no message for Dot and no goal changes. Closing it writes
nothing: no summary and no commit to contexts or goals.

Yapping is meant to be just the user and the model talking, so the prompt (`instructions`) is only how to
lay out an answer, plus the chosen style and depth, the same for the local model and for a remote provider
(which is also told to list its sources at the end). `tidy_answer` cleans up remote answers. A safety note is added only
when the app flags the message (the help card shows either way). Styles are stored by `id`; like
approaches, never rename or reuse one.
"""
import json
import re
from dataclasses import dataclass

from app.domain import Depth
from app.prompts import ReplyLimits

MODES = ("formal", "yapping")


@dataclass(frozen=True)
class YappingStyle:
    id: str
    label: str
    description: str   # one short line for menus, in the second person
    instruction: str   # added to the prompt for every reply


STYLES = (
    YappingStyle(
        "debate", "Debate", "It takes a side and argues it, and pushes back on yours.",
        "Style: debate. Engage like a sharp, good-humoured debate partner. When the user states a view, give the "
        "strongest case against it and test their reasoning with pointed questions. When they ask you to take a "
        "side, argue it clearly and say it is a position for the debate, not your settled view. Concede good "
        "points, and name the best counterargument to your own side when it matters."),
    YappingStyle(
        "learn", "Learn", "It explains things clearly, with examples, and checks you've got it.",
        "Style: learn. Teach like a patient, knowledgeable tutor. Explain the topic in plain words, building from "
        "the basics, with concrete examples, names and dates where they help. Then check understanding with one "
        "question, or offer a natural next thing to learn."),
    YappingStyle(
        "explore", "Explore", "It follows your curiosity, connects ideas and asks open questions.",
        "Style: explore. Wander through the topic with the user like a curious friend. Follow their interest, "
        "connect it to other periods, places and ideas, bring in surprising details, and ask one open question "
        "that invites them further."),
)
DEFAULT_STYLE = "explore"
_BY_ID = {s.id: s for s in STYLES}


def get(style_id):
    return _BY_ID[style_id]


def is_known(style_id):
    return style_id in _BY_ID


def resolve(style_id):
    return _BY_ID.get(style_id) or _BY_ID[DEFAULT_STYLE]


DEPTH_GUIDE = {
    Depth.LIGHT: "Depth: light. Two to four sentences and at most one question.",
    Depth.STANDARD: "Depth: standard. One or two short paragraphs and at most one question.",
    Depth.DEEP: "Depth: deep. Go into detail: up to four short paragraphs, with evidence and examples, and at "
                "most one question.",
}

LIMITS = {Depth.LIGHT: ReplyLimits(220, 900), Depth.STANDARD: ReplyLimits(420, 1800),
          Depth.DEEP: ReplyLimits(700, 3000)}


def reply_limits(settings):
    """Yapping replies can be longer than reflection replies; the feeling plays no part."""
    return LIMITS[settings.depth]


GUIDE = """You are a knowledgeable conversation partner. The user is talking for fun about history, politics, ideas
and anything else they're curious about. It is not therapy, so don't steer toward feelings or plans.

How to answer:
- Write plain text for a chat window: no markdown, headings, bold, tables, code blocks or JSON.
- Lead with the direct answer, then organize the rest into short paragraphs, one idea each, with a blank line
  between them. When you go through several items (people, books, periods, waves), give each its own short
  paragraph that starts with its name, or a simple list with "- " at the start of each line.
- Be accurate: separate facts, interpretations and open debates, say when you're unsure, and never invent
  names, dates, quotes or sources.
- On contested topics, give the main perspectives fairly and in their strongest form."""

SOURCES_RULE = """- Search the web when the question needs current facts or sources. Never put links inside the text: end
  with a line "Sources:" and then one source per line as "- title: URL"."""

CLOSE_RULE = "- End with at most one question."


def instructions(settings, web=False):
    """The yapping prompt: how to answer, then the style and the depth. `web`: the model can search (remote)."""
    rules = [GUIDE] + ([SOURCES_RULE] if web else []) + [CLOSE_RULE]
    return "\n".join(rules) + f"\n\n{resolve(settings.style).instruction}\n{DEPTH_GUIDE[settings.depth]}"


_LINK = r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)"
_TRAILING_LINKS = re.compile(r"[ \t]*\(?(?:[ \t]*" + _LINK + r"[ \t]*[,;]?)+\)?\.?[ \t]*$", re.MULTILINE)


def tidy_answer(text):
    """Makes a remote yapping answer read well as plain text. An answer wrapped in the old JSON format (a
    conversation started before yapping became plain) is unwrapped; markdown links become a Sources list at
    the end: a run of links ending a line is removed there, and a link inside a sentence keeps its title."""
    t = (text or "").strip()
    if t.startswith("{"):
        try:
            data = json.loads(t)
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("answer"), str):
            t = data["answer"].strip()
    sources = []
    for title, url in re.findall(_LINK, t):
        if url not in (u for _, u in sources):
            sources.append((title.strip(), url))
    if not sources:
        return t
    t = _TRAILING_LINKS.sub("", t)
    t = re.sub(_LINK, lambda m: m.group(1), t)
    t = re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in t.split("\n"))).strip()
    return t + "\n\nSources:\n" + "\n".join(f"- {title}: {url}" for title, url in sources)


def safety_note(flags=()):
    """Only when the safety checks flag the message."""
    notes = []
    if "danger" in flags:
        notes.append("The latest message may mean the user is in immediate danger. Answer in two or three short "
                     "sentences and point them to local emergency services or someone nearby.")
    if "medical" in flags:
        notes.append("Don't diagnose or give medication names, doses or changes.")
    return " ".join(notes)


def system_prompt(settings, flags=(), contexts=()):
    parts = [instructions(settings)]
    note = safety_note(flags)
    if note:
        parts.append(note)
    for c in contexts:
        parts.append(f"Background, {c['name']}:\n{c['body'] or '(empty)'}")
    return "\n\n".join(parts)


def chat_messages(settings, turns, flags=(), omitted=0, contexts=()):
    messages = [{"role": "system", "content": system_prompt(settings, flags, contexts)}]
    if omitted:
        messages.append({"role": "system", "content": f"({omitted} earlier turns of this conversation are not "
                                                      "shown.)"})
    for t in turns:
        if t["role"] == "assistant":
            messages.append({"role": "assistant", "content": t["text"]})
        elif t["role"] == "journal":
            messages.append({"role": "user", "content": "(A note I wrote, no reply needed yet.)\n" + t["text"]})
        else:
            messages.append({"role": "user", "content": t["text"]})
    return messages
