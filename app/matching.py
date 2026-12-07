"""Word matching between what the user wrote and their goals, milestones and contexts.

A numbered catalog (G1, M1, C1, ...) labels the user's goals, milestones and contexts for a model, with the
same label records as a remote request's labels, so a model's answer is validated the same way. The router
(`app/router.py`) uses the names to notice a message about a goal; End session (`app/session_commit.py`) uses
`reported_milestones` to double-check a milestone the user said they finished. Nothing here calls a model or
touches the database.
"""
import re
from dataclasses import dataclass, field

STRONG = 0.6          # a match this good names the item clearly

STOP = {"the", "and", "for", "with", "that", "this", "have", "has", "had", "was", "were", "are", "you", "your",
        "my", "our", "its", "it's", "i'm", "just", "about", "from", "into", "onto", "then", "than", "them",
        "they", "what", "when", "will", "would", "could", "should", "can", "not", "but", "all", "any", "one",
        "goal", "goals", "milestone", "milestones", "today", "yesterday", "week", "really", "finally",
        "able", "did", "done", "get", "got", "make", "made", "want", "need", "like", "also", "too", "very",
        "some", "more", "much", "out", "off", "now", "yet", "still", "please", "mark", "set", "let", "lets"}

# A sentence that reports something done ("I booked the exam"); it counts only together with a milestone's name.
DONE_WORDS = re.compile(r"\b(finished|completed|done with|did|achieved|accomplished|met|ticked off|booked|passed|"
                        r"handed in|submitted|sent|bought|signed up|ran|wrote|called)\b", re.I)
NOT_DONE = re.compile(r"\b(not|never|yet)\b|n't\b", re.I)      # "isn't booked yet", "didn't call"


def _stem(word):
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            word = word[:-len(suffix)]
            break
    if len(word) > 3 and word[-1] == word[-2]:          # "booked" -> "book", "running" -> "run"
        word = word[:-1]
    return word


def words(text):
    return {_stem(w) for w in re.findall(r"[a-z0-9']+", (text or "").lower())
            if (len(w) >= 3 or len(w) == 2 and any(ch.isdigit() for ch in w)) and w not in STOP}   # "5k" counts


def match_score(message, name):
    """How well the message names something, 0..1: the share of the name's words the message contains; 1 when
    the whole name appears verbatim."""
    if not name:
        return 0.0
    if name.strip().lower() in (message or "").lower():
        return 1.0
    target = words(name)
    return len(target & words(message)) / len(target) if target else 0.0


@dataclass
class Catalog:
    """Numbered goals, milestones and contexts. `labels` maps a label to {"type", "id", ...} like the remote
    request's labels; `names` maps a label to its title."""
    labels: dict = field(default_factory=dict)
    names: dict = field(default_factory=dict)
    lines: list = field(default_factory=list)
    keys: dict = field(default_factory=dict)       # label -> the words that identify it (see build_catalog)

    def score(self, label, message):
        """How well the message names this item, 0..1 (match_score on the item's own words)."""
        name = self.names.get(label, "")
        if name and name.strip().lower() in (message or "").lower():
            return 1.0
        key = self.keys.get(label) or words(name)
        return len(key & words(message)) / len(key) if key else 0.0

    def of_type(self, kind):
        return [lab for lab, v in self.labels.items() if v["type"] == kind]

    def label_for(self, record_id):
        return next((lab for lab, v in self.labels.items() if v["id"] == record_id), None)

    def names_in(self, message, threshold=0.5):
        """Labels of the goals and milestones the message seems to name."""
        return [lab for lab in self.names if self.labels[lab]["type"] in ("goal", "milestone")
                and self.score(lab, message) >= threshold]

    def text(self):
        return "\n".join(self.lines) or "(no goals or contexts yet)"


def build_catalog(goals, contexts):
    """`goals`: dicts with goal, milestones (as from PlanningMixin.goal_details); `contexts`: dicts with id,
    name, version."""
    cat, m_no = Catalog(), 0
    for gi, g in enumerate(goals, start=1):
        goal = g["goal"]
        lab = f"G{gi}"
        cat.labels[lab] = {"type": "goal", "id": goal["id"], "status": goal["status"]}
        cat.names[lab] = goal["text"]
        outcome = f" — outcome: {goal['outcome']}" if goal.get("outcome") else ""
        cat.lines.append(f"{lab} goal ({goal['status']}): {goal['text']}{outcome}")
        for m in g.get("milestones", []):
            m_no += 1
            ml = f"M{m_no}"
            cat.labels[ml] = {"type": "milestone", "id": m["id"], "goal_id": goal["id"], "status": m["status"]}
            cat.names[ml] = m["title"]
            # A milestone is identified by its own words: "exam" in "Book the exam" belongs to the goal "Pass
            # the exam", so talking about the exam doesn't point at that milestone; "booked" does.
            cat.keys[ml] = (words(m["title"]) - words(goal["text"])) or words(m["title"])
            crit = f" (done when: {m['criteria']})" if m.get("criteria") else ""
            cat.lines.append(f"  {ml} milestone of {lab} [{m['status']}]: {m['title']}{crit}")
    for ci, c in enumerate(contexts, start=1):
        lab = f"C{ci}"
        cat.labels[lab] = {"type": "context", "id": c["id"], "version": c["version"]}
        cat.names[lab] = c["name"]
        cat.lines.append(f"{lab} context: {c['name']}")
    return cat


def _settled(ranked):
    """The label a message clearly names, or None: one item at STRONG or better (or the only verbatim name
    among several), or the only item that matches at all."""
    strong = [(lab, s) for lab, s in ranked if s >= STRONG]
    if len(strong) == 1:
        return strong[0][0]
    exact = [lab for lab, s in strong if s == 1.0]
    if len(exact) == 1:
        return exact[0]
    if len(ranked) == 1 and ranked[0][1] >= 0.3:
        return ranked[0][0]
    return None


def reported_milestones(message, catalog):
    """Labels of milestones the message reports done ("I booked the exam" -> the milestone "Book the exam").
    One per sentence, and only when exactly one milestone is clearly named."""
    found = []
    for sentence in re.split(r"(?<=[.!?])\s+", message or ""):
        if not DONE_WORDS.search(sentence) or NOT_DONE.search(sentence) or re.search(r"\bgoals?\b", sentence, re.I):
            continue
        ranked = sorted([(lab, catalog.score(lab, sentence)) for lab in catalog.of_type("milestone")],
                        key=lambda s: -s[1])
        settled = _settled([s for s in ranked if s[1] > 0])
        if settled and settled not in found:
            found.append(settled)
    return found
