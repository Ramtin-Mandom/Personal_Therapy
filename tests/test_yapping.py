"""Yapping mode: its styles, prompt and limits, the style in settings snapshots, and schema 5. Synthetic text."""
import json
import sqlite3

import pytest

from app import db, yapping
from app.domain import Depth, Feeling, SessionSettings


def test_three_styles_with_a_default():
    assert [s.id for s in yapping.STYLES] == ["debate", "learn", "explore"]
    assert yapping.DEFAULT_STYLE == "explore"
    assert yapping.is_known("debate") and not yapping.is_known("person_centered") and not yapping.is_known(None)
    assert yapping.resolve("nonsense").id == "explore"
    for s in yapping.STYLES:
        assert s.label and s.description and s.instruction


def test_prompt_is_how_to_answer_plus_the_style_and_depth():
    s = SessionSettings(depth=Depth.STANDARD, style="debate")
    text = yapping.system_prompt(s)
    assert text == yapping.instructions(s)
    assert text.endswith(yapping.get("debate").instruction + "\n" + yapping.DEPTH_GUIDE[Depth.STANDARD])
    assert "short paragraphs" in text and "no markdown" in text
    assert "Sources:" not in text                                # the local model can't search
    assert "Sources:" in yapping.instructions(s, web=True)
    for workflow in ("DATA", "Guided reflection approach", "active goals", "Dot", "proposals"):
        assert workflow not in text


def test_tidy_answer_unwraps_old_json_and_moves_links_to_sources():
    raw = json.dumps({"answer": "Friedan wrote in 1963. [Text one](https://example.org/a), "
                                "[Text two](https://example.org/b)\n\nRead [an intro](https://example.org/c) first.",
                      "dot": "", "proposals": []})
    assert yapping.tidy_answer(raw) == ("Friedan wrote in 1963.\n\nRead an intro first.\n\nSources:\n"
                                        "- Text one: https://example.org/a\n- Text two: https://example.org/b\n"
                                        "- an intro: https://example.org/c")
    assert yapping.tidy_answer("No links here.") == "No links here."
    assert yapping.tidy_answer("{not json") == "{not json"


def test_feeling_does_not_shape_yapping():
    a = yapping.system_prompt(SessionSettings(feeling=Feeling.TIRED, style="learn"))
    b = yapping.system_prompt(SessionSettings(feeling=None, style="learn"))
    assert a == b


def test_contexts_are_background_and_flags_add_a_safety_note():
    s = SessionSettings(style="explore")
    text = yapping.system_prompt(s, flags={"danger", "medical"},
                                 contexts=[{"name": "History class", "body": "We are on the 1848 revolutions."}])
    assert "Background, History class:\nWe are on the 1848 revolutions." in text
    assert "immediate danger" in text and "medication" in text
    assert "immediate danger" not in yapping.system_prompt(s)


def test_messages_and_limits():
    s = SessionSettings(depth=Depth.DEEP, style="learn")
    turns = [{"role": "user", "text": "Why did Rome fall?"}, {"role": "assistant", "text": "Several reasons."},
             {"role": "journal", "text": "A note."}]
    msgs = yapping.chat_messages(s, turns, omitted=2)
    assert msgs[0]["role"] == "system" and "Depth: deep" in msgs[0]["content"]
    assert "2 earlier turns" in msgs[1]["content"]
    assert [m["role"] for m in msgs[2:]] == ["user", "assistant", "user"]
    light, deep = (yapping.reply_limits(SessionSettings(depth=d, style="learn")) for d in (Depth.LIGHT, Depth.DEEP))
    assert light.max_chars < deep.max_chars and deep.num_predict >= 600
    # Tired doesn't shorten yapping replies; there is no feeling in this mode
    tired = yapping.reply_limits(SessionSettings(feeling=Feeling.TIRED, depth=Depth.DEEP, style="learn"))
    assert tired == deep


def test_style_in_settings_snapshot_only_for_yapping():
    formal = SessionSettings(feeling=Feeling.SAD)
    assert "style" not in json.loads(formal.to_json())
    yap = SessionSettings(style="debate")
    assert json.loads(yap.to_json())["style"] == "debate"
    assert SessionSettings.from_json(yap.to_json()).style == "debate"
    assert SessionSettings.from_json(formal.to_json()).style is None


def test_schema_5_adds_mode_and_style_and_old_sessions_are_formal(tmp_path):
    path = str(tmp_path / "r.db")
    c = db.connect(path)
    c.execute("INSERT INTO sessions(id, title, persistence, state, created_utc, updated_utc) "
              "VALUES('s1', 'Monday evening', 'saved', 'open', '2026-12-01T10:00:00+00:00', "
              "'2026-12-01T10:00:00+00:00')")
    c.commit()
    # make it look like a schema 4 database
    c.execute("ALTER TABLE sessions DROP COLUMN mode")
    c.execute("ALTER TABLE sessions DROP COLUMN yap_style")
    c.execute("UPDATE meta SET value = '4' WHERE key = 'schema_version'")
    c.commit()
    c.close()
    c = db.connect(path)
    assert db.schema_version(c) == db.SCHEMA_VERSION == 5
    row = c.execute("SELECT mode, yap_style FROM sessions WHERE id = 's1'").fetchone()
    assert (row["mode"], row["yap_style"]) == ("formal", "explore")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("UPDATE sessions SET mode = 'chatty' WHERE id = 's1'")
    c.close()


def test_remote_yapping_request_is_just_the_message():
    from app import remote_request
    s = SessionSettings(style="learn", depth=Depth.LIGHT)
    r = remote_request.build_yapping(s, set(), "T-1", "Why did Rome fall?", [], [])
    assert r.kind == "yapping" and r.render() == "Why did Rome fall?"
    assert remote_request.header_for("yapping", s) == yapping.instructions(s, web=True)   # layout, style, depth
    assert remote_request.header_for("reflection") is remote_request.HEADER


def test_remote_yapping_request_adds_only_what_the_user_chose_or_the_provider_missed():
    from app import remote_request
    s = SessionSettings(style="learn", depth=Depth.LIGHT)
    ctx = [{"id": "c1", "name": "History class", "body": "The late Republic.", "version": 1}]
    history = [{"role": "user", "text": "Earlier."}, {"role": "assistant", "text": "Yes."}]
    r = remote_request.build_yapping(s, {"danger"}, "T-1", "Why did Rome fall?", ctx, history)
    text = r.render()
    assert text.startswith("(Note from the app:") and "emergency" in text
    assert "Background, History class:\nThe late Republic." in text
    assert "Earlier in this conversation:\nMe: Earlier.\nYou: Yes." in text
    assert text.endswith("Why did Rome fall?")
    for workflow in ("YAPPING REQUEST", "Style:", "Depth:", "<<DATA", "APP REQUEST", "Approach:", "Feeling:", "T-1"):
        assert workflow not in text
    assert "goals" not in {sec.key for sec in r.sections}
    # editing or removing blocks in the preview keeps it a yapping request
    assert r.without("history").kind == "yapping" and r.with_edit("message", "Why?").kind == "yapping"
