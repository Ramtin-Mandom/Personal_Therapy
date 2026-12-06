Write the Python module `app/review_parse.py` (standard library only: json, re, uuid, dataclasses). It turns a
local model's end-of-session JSON into a draft summary and a list of proposals the user will review.

1. `KINDS = ("pattern", "preference", "helpful_strategy", "unhelpful_strategy", "next_step", "progress", "setback")`
   `DECISIONS = ("undecided", "approved", "discarded")`

2. `class ReviewParseError(ValueError)`.

3. `@dataclass(frozen=True) class Proposal` with fields in this order:
   `id: str`, `kind: str`, `text: str`, `source_turn_ids: tuple`, `origin: str`,
   `decision: str = "undecided"`, `goal_id: str | None = None`.
   Method `replace(self, **changes) -> Proposal`: returns `dataclasses.replace(self, **changes)`, but first raise
   ValueError if "decision" is in changes and not in DECISIONS, or "kind" is in changes and not in KINDS.

4. `parse_review(text: str, valid_turn_ids: set, user_turn_ids: set) -> tuple[str, list[Proposal]]`
   a. Define the module constant `FENCE = "`" * 3` (three backtick characters; build it this way, never write
      three backticks literally in the source). If FENCE occurs in the text, take the part after the first
      FENCE, drop a leading "json" word if present, and cut it at the next FENCE (if any). Then json.loads the
      stripped result. On a JSON error raise ReviewParseError.
   b. The result must be a dict, and its "summary" (default "") must be a str; otherwise raise ReviewParseError.
      summary = data["summary"].strip()[:1500]
   c. proposals list = data.get("proposals", []); if it is not a list, treat it as [].
   d. For each item, in order, skip it unless ALL of these hold:
      - item is a dict; item.get("kind") is in KINDS;
      - text = str(item.get("text", "")).strip()[:300] is non-empty;
      - sources = the entries of item.get("source_turn_ids", []) (if not a list, treat as []) that are str and
        in valid_turn_ids, keeping order and dropping duplicates; at least one remains;
      - text.lower() was not already used by an earlier accepted proposal.
      Stop after 8 accepted proposals.
   e. origin = "user_statement" if item.get("speaker") == "user" AND every source id is in user_turn_ids;
      otherwise "model_inference".
   f. Each accepted proposal gets `id=uuid.uuid4().hex`, `source_turn_ids=tuple(sources)`, decision "undecided",
      goal_id None.
   Return (summary, proposals).

5. `proposals_to_json(proposals: list[Proposal]) -> str`: json.dumps of a list of dicts with keys
   id, kind, text, source_turn_ids (as a list), origin, decision, goal_id.

6. `proposals_from_json(text: str) -> list[Proposal]`: the inverse (source_turn_ids back to a tuple).
