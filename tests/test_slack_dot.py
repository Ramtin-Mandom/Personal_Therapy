"""The Slack client for Send to Dot (app/slack_dot.py) against a mocked Slack Web API. No network; synthetic
IDs and text only."""
import json
import socket
import urllib.error
import urllib.parse

import pytest

from app import slack_dot as sd

ME = {"ok": True, "user_id": "U0ME", "team_id": "T0TEAM", "team": "Synthetic Co", "user": "sam"}
DOT = {"id": "U0DOT1234", "name": "Dot", "is_bot": True,
       "profile": {"display_name": "Dot", "real_name": "Dot"}}
SCOPES = "chat:write,im:write,users:read"


class FakeSlack:
    """Answers Web API calls from a table; records each call's method and parameters."""

    def __init__(self, scopes=SCOPES, **answers):
        self.scopes = scopes
        self.calls = []
        self.answers = {"auth.test": ME, "users.list": {"ok": True, "members": [DOT]},
                        "users.info": {"ok": True, "user": DOT},
                        "conversations.open": {"ok": True, "channel": {"id": "D0DM"}},
                        "chat.postMessage": {"ok": True, "channel": "D0DM", "ts": "1765000000.000100"}}
        self.answers.update(answers)

    def __call__(self, url, body, headers, timeout):
        method = url.rsplit("/", 1)[1]
        params = dict(urllib.parse.parse_qsl(body.decode()))
        self.calls.append((method, params))
        assert headers["Authorization"].startswith("Bearer ")
        answer = self.answers[method]
        if isinstance(answer, BaseException):
            raise answer
        if callable(answer):
            answer = answer(params)
        status = answer.pop("_status", 200) if isinstance(answer, dict) else 200
        hdrs = {"X-OAuth-Scopes": self.scopes} if self.scopes is not None else {}
        return status, hdrs, json.dumps(answer).encode()

    def methods(self):
        return [m for m, _ in self.calls]


def client(fake, token="xoxp-synthetic"):
    return sd.SlackClient(token, transport=fake)


DEST = sd.Destination("T0TEAM", "Synthetic Co", "U0ME", "sam", "U0DOT1234", "Dot", "D0DM", "auto")


# ---------------------------------------------------------------- setup

def test_verify_finds_dot_by_name_and_saves_stable_ids():
    fake = FakeSlack()
    dest = sd.verify(client(fake))
    assert dest == DEST
    assert fake.methods() == ["auth.test", "users.list", "conversations.open"]
    assert fake.calls[2][1]["users"] == "U0DOT1234"


def test_verify_by_member_id_uses_users_info():
    fake = FakeSlack()
    assert sd.verify(client(fake), "U0DOT1234").dot_id == "U0DOT1234"
    assert "users.info" in fake.methods() and "users.list" not in fake.methods()


def test_name_lookup_pages_and_ignores_deleted_members():
    pages = iter([{"ok": True, "members": [{"id": "U1", "name": "someone"}],
                   "response_metadata": {"next_cursor": "c2"}},
                  {"ok": True, "members": [dict(DOT, id="U0OLD", deleted=True), DOT]}])
    fake = FakeSlack(**{"users.list": lambda p: next(pages)})
    assert sd.verify(client(fake)).dot_id == "U0DOT1234"
    assert fake.calls[2][1]["cursor"] == "c2"


@pytest.mark.parametrize("token, code", [("xoxb-bot", "bot_token"), ("not-a-token", "token_format")])
def test_only_a_user_token_can_post_into_your_dm(token, code):
    fake = FakeSlack()
    with pytest.raises(sd.SlackError) as e:
        sd.verify(client(fake, token))
    assert e.value.code == code and fake.calls == []


def test_missing_lookup_scopes_are_named():
    with pytest.raises(sd.SlackError) as e:
        sd.verify(client(FakeSlack(scopes="chat:write")))
    assert e.value.code == "missing_scope" and "users:read" in str(e.value) and "im:write" in str(e.value)


def test_without_chat_write_the_setup_is_manual_handoff_only():
    assert sd.verify(client(FakeSlack(scopes="im:write,users:read"))).mode == "manual"


@pytest.mark.parametrize("members, code", [([], "dot_not_found"), ([DOT, dict(DOT, id="U0TWO")], "dot_ambiguous")])
def test_dot_must_match_exactly_one_member(members, code):
    with pytest.raises(sd.SlackError) as e:
        sd.verify(client(FakeSlack(**{"users.list": {"ok": True, "members": members}})))
    assert e.value.code == code and "member ID" in str(e.value)


def test_the_dm_must_be_a_direct_message():
    fake = FakeSlack(**{"conversations.open": {"ok": True, "channel": {"id": "C0PUBLIC"}}})
    with pytest.raises(sd.SlackError) as e:
        sd.verify(client(fake))
    assert e.value.code == "not_a_dm"


def test_dot_cannot_be_yourself():
    fake = FakeSlack(**{"users.list": {"ok": True, "members": [dict(DOT, id="U0ME")]}})
    with pytest.raises(sd.SlackError) as e:
        sd.verify(client(fake))
    assert e.value.code == "dot_is_you"


# ---------------------------------------------------------------- sending

def test_post_sends_exactly_the_text_to_the_saved_dm():
    fake = FakeSlack()
    assert sd.post(client(fake), DEST, "  Hello Dot  ") == "1765000000.000100"
    posts = [p for m, p in fake.calls if m == "chat.postMessage"]
    assert posts == [{"channel": "D0DM", "text": "Hello Dot", "unfurl_links": "false", "unfurl_media": "false"}]


def test_a_timeout_while_posting_means_delivery_unknown():
    fake = FakeSlack(**{"chat.postMessage": socket.timeout("timed out")})
    with pytest.raises(sd.DeliveryUnknown):
        sd.post(client(fake), DEST, "Hello Dot")
    assert fake.methods().count("chat.postMessage") == 1          # never retried


@pytest.mark.parametrize("answer", [ConnectionResetError(), {"_status": 502, "ok": False},
                                    {"ok": True, "channel": "D0OTHER", "ts": "1"}])
def test_other_uncertain_outcomes_are_delivery_unknown(answer):
    with pytest.raises(sd.DeliveryUnknown):
        sd.post(client(FakeSlack(**{"chat.postMessage": answer})), DEST, "Hello Dot")


@pytest.mark.parametrize("answer, code", [
    ({"_status": 429, "ok": False, "error": "ratelimited"}, "ratelimited"),
    ({"ok": False, "error": "channel_not_found"}, "channel_not_found"),
    (urllib.error.URLError(ConnectionRefusedError()), "network"),
])
def test_refusals_mean_not_sent(answer, code):
    with pytest.raises(sd.SlackError) as e:
        sd.post(client(FakeSlack(**{"chat.postMessage": answer})), DEST, "Hello Dot")
    assert e.value.code == code


def test_permission_errors_ask_for_a_manual_handoff():
    assert sd.SlackError("missing_scope").handoff and sd.SlackError("cannot_dm_bot").handoff
    assert not sd.SlackError("ratelimited").handoff


def test_a_token_that_changed_owner_is_refused_before_posting():
    fake = FakeSlack(**{"auth.test": dict(ME, user_id="U0SOMEONE")})
    with pytest.raises(sd.SlackError) as e:
        sd.post(client(fake), DEST, "Hello Dot")
    assert e.value.code == "identity_changed" and "chat.postMessage" not in fake.methods()


@pytest.mark.parametrize("text, code", [("   ", "empty"), ("x" * (sd.MAX_CHARS + 1), "too_long")])
def test_empty_or_too_long_text_is_refused_locally(text, code):
    fake = FakeSlack()
    with pytest.raises(sd.SlackError) as e:
        sd.post(client(fake), DEST, text)
    assert e.value.code == code and fake.calls == []


def test_errors_never_contain_the_message_text():
    for answer in (socket.timeout(), {"ok": False, "error": "channel_not_found"}):
        with pytest.raises(Exception) as e:
            sd.post(client(FakeSlack(**{"chat.postMessage": answer})), DEST, "A private sentence")
        assert "A private sentence" not in str(e.value)


def test_conversation_link_opens_the_dm_in_slack_desktop():
    assert sd.conversation_link(DEST) == "slack://channel?team=T0TEAM&id=D0DM"
    assert sd.conversation_link(sd.Destination(**{**DEST.__dict__, "channel_id": ""})) == \
        "slack://user?team=T0TEAM&id=U0DOT1234"


def test_destination_round_trips_as_json():
    assert sd.Destination.from_json(DEST.to_json()) == DEST and sd.Destination.from_json("") is None
