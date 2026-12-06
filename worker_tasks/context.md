Write the Python module `app/context.py` (standard library only). It selects what conversation context
goes into a model request. Inputs are plain dicts; never modify the input lists or dicts.

1. `estimate_tokens(text: str) -> int`: `max(1, math.ceil(len(text) / 4))`.

2. `select_recent_turns(turns: list[dict], budget_tokens: int) -> tuple[list[dict], int]`
   Each turn is a dict with at least "id", "role", "text". The list is in conversation order (oldest first).
   - Walk from the newest turn backwards, adding `estimate_tokens(turn["text"])` to a running total.
   - The newest turn is ALWAYS selected, even if it alone exceeds the budget.
   - For every older turn: if total + its tokens <= budget_tokens, select it and continue; otherwise STOP
     (do not look at any older turns: the selected window must be contiguous).
   - Return (selected turns in original oldest-first order, number of turns not selected).
   - Empty input returns ([], 0).

3. `STOPWORDS`: a set of common English words of 4+ letters to ignore, containing at least:
   this, that, with, have, been, just, about, from, what, when, then, them, they, there, their, were,
   will, would, could, should, into, your, yours, very, really, some, more, much, also, than, like, feel,
   feels, felt, because, only, even, still, here.
   (Do not include "keep", "putting", "practice", "sheet".)

4. `topic_words(text: str) -> set[str]`: lowercase the text, find words with `re.findall(r"[a-z']+", ...)`,
   strip apostrophes from each word's ends, keep words of length >= 4 that are not in STOPWORDS. Return a set.

5. `rank_memories(memories: list[dict], pinned_goal_id: str | None, words: set[str], limit: int) -> list[dict]`
   Each memory dict has "id", "goal_id" (str or None), "tags" (comma-separated string, may be empty, any
   case) and "confirmed_utc" (ISO 8601 string; these compare correctly as strings).
   - score = 100 if pinned_goal_id is not None and memory["goal_id"] == pinned_goal_id, else 0;
     plus 10 for each tag (stripped, lowercased, non-empty) that is in `words`.
   - Sort by score descending, then confirmed_utc descending (newest first).
   - Return the first `limit` memories (the original dict objects). limit <= 0 returns [].
