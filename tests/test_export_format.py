import json

from app.export_format import to_json, to_markdown

DATA = {
    "sessions": [{
        "id": "s1", "title": "Monday evening", "state": "reviewed", "created_utc": "2026-12-07T18:00:00+00:00",
        "summary": "Talked about starting small.",
        "turns": [
            {"id": "t1", "role": "user", "text": "I opened the sheet.", "created_utc": "2026-12-07T18:01:00+00:00"},
            {"id": "t2", "role": "assistant", "text": "What helped?", "created_utc": "2026-12-07T18:01:05+00:00"},
            {"id": "t3", "role": "journal", "text": "Felt calmer.", "created_utc": "2026-12-07T18:05:00+00:00"},
        ],
    }],
    "goals": [{
        "id": "g1", "text": "Practice twice a week", "status": "active", "target": "", "target_date": None,
        "progress": [{"id": "p1", "kind": "setback", "note": "Stopped after opening", "entry_date": "2026-12-08"},
                     {"id": "p2", "kind": "progress", "note": "Opened one question", "entry_date": "2026-12-07"}],
    }],
    "memories": [{"id": "m1", "kind": "helpful_strategy", "text": "Opening one question helped",
                  "origin": "user_statement", "confirmed_utc": "2026-12-07T19:00:00+00:00"}],
}


def test_to_json_wraps_with_schema_version():
    text = to_json(DATA, exported_utc="2026-12-08T10:00:00+00:00")
    data = json.loads(text)
    assert data["format"] == "reflection-export"
    assert data["schema_version"] == 2
    assert data["exported_utc"] == "2026-12-08T10:00:00+00:00"
    assert data["sessions"] == DATA["sessions"]
    assert data["goals"] == DATA["goals"]
    assert data["memories"] == DATA["memories"]
    assert text.endswith("\n")
    assert "\n  " in text  # indented


def test_to_json_keeps_unicode_readable():
    text = to_json({"sessions": [], "goals": [], "memories": [{"text": "Café · ok"}]}, exported_utc="x")
    assert "Café · ok" in text


def test_to_markdown_full():
    md = to_markdown(DATA, exported_utc="2026-12-08T10:00:00+00:00")
    assert md == (
        "# Reflection export\n"
        "\n"
        "Exported 2026-12-08T10:00:00+00:00. This file contains private reflections.\n"
        "\n"
        "## Contexts\n"
        "\n"
        "None.\n"
        "\n"
        "## Goals\n"
        "\n"
        "### Practice twice a week (active)\n"
        "\n"
        "- 2026-12-08 · Setback · Stopped after opening\n"
        "- 2026-12-07 · Progress · Opened one question\n"
        "\n"
        "## Approved memory\n"
        "\n"
        "- Helpful strategy: Opening one question helped (your statement)\n"
        "\n"
        "## Sessions\n"
        "\n"
        "### Monday evening\n"
        "\n"
        "Summary: Talked about starting small.\n"
        "\n"
        "**You:** I opened the sheet.\n"
        "\n"
        "**Reflection:** What helped?\n"
        "\n"
        "**Journal:** Felt calmer.\n"
    )


def test_to_markdown_empty_sections_and_model_inference():
    data = {"sessions": [{"id": "s", "title": "Sunday morning", "turns": [], "summary": None}],
            "goals": [{"id": "g", "text": "Sleep earlier", "status": "paused", "progress": []}],
            "memories": [{"id": "m", "kind": "next_step", "text": "Try ten minutes", "origin": "model_inference"}]}
    md = to_markdown(data, exported_utc="T")
    assert "### Sleep earlier (paused)\n\nNo entries yet.\n" in md
    assert "- Next step: Try ten minutes (suggested by the model, approved by you)\n" in md
    assert "### Sunday morning\n\nNo turns.\n" in md
    assert "Summary:" not in md


def test_to_markdown_nothing():
    md = to_markdown({"sessions": [], "goals": [], "memories": []}, exported_utc="T")
    assert "## Goals\n\nNone.\n" in md
    assert "## Approved memory\n\nNone.\n" in md
    assert md.endswith("## Sessions\n\nNone.\n")


def test_markdown_includes_contexts_milestones_and_completion():
    data = {"contexts": [{"id": "c1", "name": "Study", "body": "Second year."}],
            "goals": [{"text": "Pass", "status": "completed", "outcome": "A pass", "completed_utc": "2026-12-06T10:00:00",
                       "context_ids": ["c1"], "progress": [{"entry_date": "2026-12-05", "kind": "note", "note": "Calm"}],
                       "milestones": [{"title": "Book", "criteria": "Email", "status": "met"},
                                      {"title": "Mock", "criteria": "", "status": "open"}]}],
            "memories": []}
    md = to_markdown(data, "2026-12-06T12:00:00+00:00")
    assert "## Contexts" in md and "### Study" in md and "Second year." in md
    assert "Outcome: A pass" in md and "Completed: 2026-12-06" in md and "Contexts: Study" in md
    assert "- [x] Book (done when: Email)" in md and "- [ ] Mock" in md and "2026-12-05 · Note · Calm" in md
    assert json.loads(to_json(data, "x"))["contexts"][0]["name"] == "Study"
