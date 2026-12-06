from app.context import estimate_tokens, rank_memories, select_recent_turns, topic_words


def turn(i, text, role="user"):
    return {"id": f"t{i}", "role": role, "text": text}


def test_estimate_tokens():
    assert estimate_tokens("") == 1
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("abcde") == 2
    assert estimate_tokens("x" * 400) == 100


def test_select_recent_turns_all_fit():
    turns = [turn(1, "a" * 40), turn(2, "b" * 40, "assistant"), turn(3, "c" * 40)]
    selected, omitted = select_recent_turns(turns, budget_tokens=100)
    assert [t["id"] for t in selected] == ["t1", "t2", "t3"]
    assert omitted == 0


def test_select_recent_turns_drops_oldest_first():
    turns = [turn(1, "a" * 400), turn(2, "b" * 40), turn(3, "c" * 40)]
    selected, omitted = select_recent_turns(turns, budget_tokens=30)
    assert [t["id"] for t in selected] == ["t2", "t3"]
    assert omitted == 1


def test_select_recent_turns_stops_at_first_turn_that_does_not_fit():
    # t2 is too big, so t1 is also omitted even though it would fit: the window stays contiguous.
    turns = [turn(1, "a" * 4), turn(2, "b" * 400), turn(3, "c" * 40)]
    selected, omitted = select_recent_turns(turns, budget_tokens=20)
    assert [t["id"] for t in selected] == ["t3"]
    assert omitted == 2


def test_select_recent_turns_always_keeps_newest():
    turns = [turn(1, "a" * 40), turn(2, "z" * 4000)]
    selected, omitted = select_recent_turns(turns, budget_tokens=10)
    assert [t["id"] for t in selected] == ["t2"]
    assert omitted == 1


def test_select_recent_turns_empty():
    assert select_recent_turns([], budget_tokens=10) == ([], 0)


def test_topic_words():
    assert topic_words("I keep putting off my practice sheet, the PRACTICE sheet!") == \
        {"keep", "putting", "practice", "sheet"}


def test_topic_words_ignores_stopwords_and_short_words():
    assert topic_words("this that with have been just about from what when") == set()
    assert topic_words("") == set()


def mem(i, goal=None, tags="", when="2026-12-01T10:00:00+00:00"):
    return {"id": f"m{i}", "text": f"memory {i}", "kind": "pattern", "goal_id": goal,
            "tags": tags, "confirmed_utc": when}


def test_rank_memories_pinned_goal_first():
    ms = [mem(1, tags="sleep"), mem(2, goal="g1"), mem(3, tags="practice")]
    ranked = rank_memories(ms, pinned_goal_id="g1", words={"practice"}, limit=3)
    assert [m["id"] for m in ranked] == ["m2", "m3", "m1"]


def test_rank_memories_tag_overlap_then_recency():
    ms = [mem(1, tags="practice,sheet", when="2026-11-01T00:00:00+00:00"),
          mem(2, tags="practice", when="2026-12-03T00:00:00+00:00"),
          mem(3, tags="", when="2026-12-04T00:00:00+00:00"),
          mem(4, tags="Practice", when="2026-12-02T00:00:00+00:00")]
    ranked = rank_memories(ms, pinned_goal_id=None, words={"practice", "sheet"}, limit=10)
    assert [m["id"] for m in ranked] == ["m1", "m2", "m4", "m3"]


def test_rank_memories_limit_and_no_mutation():
    ms = [mem(i, when=f"2026-12-0{i}T00:00:00+00:00") for i in range(1, 6)]
    before = [dict(m) for m in ms]
    ranked = rank_memories(ms, pinned_goal_id=None, words=set(), limit=2)
    assert [m["id"] for m in ranked] == ["m5", "m4"]
    assert ms == before


def test_rank_memories_zero_limit():
    assert rank_memories([mem(1)], pinned_goal_id=None, words=set(), limit=0) == []
