"""Local redaction before a remote send. The local model is faked; all text is synthetic."""
import json

import pytest

from app import redaction as rd
from app.ollama_client import CancelToken, ModelError


class FakeLocal:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def chat(self, model, messages, num_predict, token, **kw):
        self.calls.append({"messages": messages, **kw})
        if isinstance(self.reply, Exception):
            raise self.reply
        return (self.reply(messages) if callable(self.reply) else self.reply), 10


def model_answer(segments, entities):
    return json.dumps({"segments": [{"key": k, "text": v} for k, v in segments.items()],
                       "entities": [{"placeholder": p, "original": o, "kind": k} for p, o, k in entities]})


def test_deterministic_pass_catches_contact_details():
    mapping = {}
    out = rd.pre_pass("Mail sam.lee@example.com or call +1 604 555 0142, see https://example.org/x id 12345678",
                      mapping)
    assert "example.com" not in out and "555" not in out and "example.org" not in out and "12345678" not in out
    assert "[EMAIL_1]" in out and "[PHONE_1]" in out and "[LINK_1]" in out and "[NUMBER_1]" in out
    assert mapping["[EMAIL_1]"] == "sam.lee@example.com"


def test_apply_known_and_restore_round_trip():
    mapping = {"[PERSON_1]": "Sam Lee", "[PLACE_1]": "Burnaby"}
    text = "sam lee drove to Burnaby with SAM LEE."
    red = rd.apply_known(text, mapping)
    assert red == "[PERSON_1] drove to [PLACE_1] with [PERSON_1]."
    assert rd.restore(red, mapping) == "Sam Lee drove to Burnaby with Sam Lee."
    assert rd.leaks(red, mapping) == [] and rd.leaks(text, mapping) == ["Burnaby", "Sam Lee"]


def test_apply_known_respects_word_boundaries():
    assert rd.apply_known("Samantha and Sam", {"[PERSON_1]": "Sam"}) == "Samantha and [PERSON_1]"


def test_redact_maps_model_placeholders_to_session_numbering():
    mapping = {"[PERSON_1]": "Alex"}        # already known in this session
    local = FakeLocal(model_answer(
        {"message": "[PERSON_1] and [PERSON_2] argued at [PLACE_1].", "context:c1": "Works at [ORG_1]."},
        [("[PERSON_2]", "Jordan", "PERSON"), ("[PLACE_1]", "Metrotown", "PLACE"), ("[ORG_1]", "Acme Ltd", "ORG")]))
    r = rd.Redactor(local, "qwen3.5:9b")
    out, new = r.redact({"message": "Alex and Jordan argued at Metrotown.", "context:c1": "Works at Acme Ltd."},
                        mapping, CancelToken())
    assert out["message"] == "[PERSON_1] and [PERSON_2] argued at [PLACE_1]."
    assert out["context:c1"] == "Works at [ORG_1]."
    assert new == {"[PERSON_2]": "Jordan", "[PLACE_1]": "Metrotown", "[ORG_1]": "Acme Ltd"}
    sent = local.calls[0]["messages"][1]["content"]
    assert "Alex" not in sent and "[PERSON_1]" in sent        # known names are replaced before the model sees them
    # No schema-constrained output: qwen3.5 in Ollama never starts generating with this schema.
    assert local.calls[0].get("json_schema") is None
    assert local.calls[0]["messages"][0]["content"] == rd.REDACT_SYSTEM


def test_model_placeholder_clash_is_renumbered():
    mapping = {"[PERSON_1]": "Alex"}
    # the model reuses [PERSON_1] for a new person; the app must not merge them
    local = FakeLocal(model_answer({"message": "[PERSON_1] met [PERSON_1]."}, [("[PERSON_1]", "Jordan", "PERSON")]))
    out, new = rd.Redactor(local, "m").redact({"message": "Alex met Jordan."}, mapping, CancelToken())
    assert new == {"[PERSON_2]": "Jordan"}
    assert out["message"] == "[PERSON_1] met [PERSON_2]." or out["message"] == "[PERSON_2] met [PERSON_2]."
    assert "Jordan" not in out["message"] and "Alex" not in out["message"]


def test_known_entity_reported_again_reuses_its_placeholder():
    mapping = {"[PERSON_1]": "Jordan"}
    local = FakeLocal(model_answer({"message": "Saw [PERSON_9]."}, [("[PERSON_9]", "jordan", "PERSON")]))
    out, new = rd.Redactor(local, "m").redact({"message": "Saw Jordan."}, mapping, CancelToken())
    assert out["message"] == "Saw [PERSON_1]." and new == {}


def test_original_left_in_text_is_caught_by_the_app():
    local = FakeLocal(model_answer({"message": "Jordan was there, [PERSON_1] too."},
                                   [("[PERSON_1]", "Jordan", "PERSON")]))
    out, _ = rd.Redactor(local, "m").redact({"message": "Jordan was there."}, {}, CancelToken())
    assert "Jordan" not in out["message"]


@pytest.mark.parametrize("reply", [
    "not json",
    json.dumps({"segments": [], "entities": []}),                                  # a segment went missing
    json.dumps({"segments": [{"key": "message", "text": ""}], "entities": []}),    # emptied a real message
    ModelError("unavailable"),
])
def test_failures_raise_redaction_error(reply):
    with pytest.raises(rd.RedactionError):
        rd.Redactor(FakeLocal(reply), "m").redact({"message": "Something private."}, {}, CancelToken())


@pytest.mark.parametrize("wrap", ["{}", "```json\n{}\n```", "Here it is:\n```\n{}\n```", "Sure. {} Done."])
def test_reply_wrapped_in_a_fence_or_prose_is_read(wrap):
    body = model_answer({"message": "Saw [PERSON_1]."}, [("[PERSON_1]", "Jordan", "PERSON")])
    out, new = rd.Redactor(FakeLocal(wrap.replace("{}", body)), "m").redact({"message": "Saw Jordan."}, {},
                                                                          CancelToken())
    assert out["message"] == "Saw [PERSON_1]." and new == {"[PERSON_1]": "Jordan"}


def test_entity_original_not_in_input_is_ignored():
    # an invented "original" must not become a mapping entry (it would be restored into replies)
    local = FakeLocal(model_answer({"message": "Felt low today."}, [("[PERSON_1]", "Nobody Real", "PERSON")]))
    out, new = rd.Redactor(local, "m").redact({"message": "Felt low today."}, {}, CancelToken())
    assert new == {} and out["message"] == "Felt low today."


def test_empty_segments_skip_the_model():
    local = FakeLocal("unused")
    out, new = rd.Redactor(local, "m").redact({"message": "   "}, {}, CancelToken())
    assert out == {"message": ""} and new == {} and local.calls == []


def test_mapping_storage(conn):
    conn.execute("INSERT INTO sessions(id, title, persistence, state, created_utc, updated_utc) "
                 "VALUES('s', 't', 'saved', 'open', 'x', 'x')")
    rd.save_entries(conn, "s", {"[PERSON_1]": "Alex", "[PLACE_1]": "Metrotown"})
    rd.save_entries(conn, "s", {"[PERSON_1]": "Alex"})
    assert rd.load_map(conn, "s") == {"[PERSON_1]": "Alex", "[PLACE_1]": "Metrotown"}
    conn.execute("DELETE FROM sessions WHERE id = 's'")
    assert rd.load_map(conn, "s") == {}
