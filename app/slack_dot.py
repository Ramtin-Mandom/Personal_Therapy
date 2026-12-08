"""Send to Dot: one reviewed message from you into your existing Slack DM with the agent Dot.

Who can post there: only you. A bot token from another Slack app can't post into the DM between you and Dot;
it would open its own DM instead. So the app uses a Slack *user* token (xoxp-…) from a small Slack app you
install for yourself, with the user scopes chat:write, im:write and users:read. Messages appear as written
by you, exactly as when you type in Slack Desktop. The feature is outbound only: it never reads messages.

Setup (`verify`) checks the token's identity and scopes, finds Dot by its name or member ID, opens (that is,
looks up) the existing DM with `conversations.open` and returns stable IDs: team, you, Dot and the DM channel.
Sends go to the saved channel ID, so a renamed Dot or a lookalike name can't redirect them.

`post` makes exactly one `chat.postMessage` call and never retries. A timeout or a dropped connection after
the request may have reached Slack raises `DeliveryUnknown`: the message may or may not be there, and only
the user decides whether to send again. Message text never appears in errors.
"""
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass

API = "https://slack.com/api/"
DOT_NAME = "Dot"                       # a default only: setup takes the name Slack shows for Dot, or its member ID
SCOPES_AUTO = ("chat:write", "im:write", "users:read")
TIMEOUT = 15
MAX_CHARS = 4000
USER_PAGES = 40                         # users.list pages of 200 searched for Dot's name
MEMBER_ID = re.compile(r"^[UWB][A-Z0-9]{6,}$")

# Errors that mean automatic sending isn't allowed for this token or DM: hand off to Slack Desktop instead.
HANDOFF_ERRORS = {"missing_scope", "not_allowed_token_type", "restricted_action", "cannot_dm_bot",
                  "not_in_channel", "channel_not_found", "is_archived", "ekm_access_denied",
                  "access_denied", "no_permission", "team_access_not_granted"}


class SlackError(Exception):
    """Slack answered and refused, or the request never left this computer: nothing was posted."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code

    @property
    def handoff(self):
        return self.code in HANDOFF_ERRORS


class DeliveryUnknown(Exception):
    """The request may have reached Slack but no answer came back (timeout, dropped connection)."""


@dataclass
class Destination:
    team_id: str
    team_name: str
    user_id: str
    user_name: str
    dot_id: str
    dot_name: str
    channel_id: str
    mode: str                 # auto: chat:write works here; manual: open Slack and paste

    def to_json(self):
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text):
        return cls(**json.loads(text)) if text else None


def urllib_transport(url, body, headers, timeout):
    """POSTs and returns (status, response headers, body bytes). Raises socket.timeout or OSError."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() or b"{}"


class SlackClient:
    def __init__(self, token, transport=urllib_transport, timeout=TIMEOUT):
        self.token = token
        self.transport = transport
        self.timeout = timeout
        self.scopes = None            # filled from the X-OAuth-Scopes header of the last answer

    def call(self, method, sends=False, **params):
        """One Web API call. `sends` marks a call that posts: a timeout then means DeliveryUnknown, where for
        a read it only means the read failed."""
        body = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None}).encode()
        headers = {"Authorization": f"Bearer {self.token}",
                   "Content-Type": "application/x-www-form-urlencoded; charset=utf-8"}
        try:
            status, resp_headers, raw = self.transport(API + method, body, headers, self.timeout)
        except (socket.timeout, TimeoutError) as e:
            if sends:
                raise DeliveryUnknown("Slack didn't answer in time") from e
            raise SlackError("timeout", "Slack didn't answer in time") from e
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", None)
            if sends and isinstance(reason, (socket.timeout, TimeoutError)):
                raise DeliveryUnknown("Slack didn't answer in time") from e
            raise SlackError("network", "Couldn't reach Slack. Check the internet connection.") from e
        except (ConnectionResetError, ConnectionAbortedError) as e:
            if sends:
                raise DeliveryUnknown("The connection dropped before Slack answered") from e
            raise SlackError("network", "The connection to Slack dropped.") from e
        except OSError as e:
            raise SlackError("network", "Couldn't reach Slack. Check the internet connection.") from e
        scopes = {k.lower(): v for k, v in (resp_headers or {}).items()}.get("x-oauth-scopes")
        if scopes is not None:
            self.scopes = {s.strip() for s in scopes.split(",") if s.strip()}
        if status == 429:
            raise SlackError("ratelimited", "Slack is rate-limiting requests. Nothing was sent; try again later.")
        if status >= 500:
            if sends:
                raise DeliveryUnknown(f"Slack answered with an error ({status})")
            raise SlackError("server", f"Slack had a problem ({status}).")
        try:
            data = json.loads(raw or b"{}")
        except ValueError as e:
            if sends:
                raise DeliveryUnknown("Slack's answer couldn't be read") from e
            raise SlackError("bad_response", "Slack's answer couldn't be read.") from e
        if not data.get("ok"):
            raise SlackError(str(data.get("error") or "unknown_error"))
        return data


# ---------------------------------------------------------------- setup

def _matches(user, name):
    p = user.get("profile") or {}
    wanted = name.strip().lstrip("@").lower()
    return wanted in {str(v).strip().lower() for v in (user.get("name"), user.get("real_name"),
                                                         p.get("display_name"), p.get("real_name"),
                                                         p.get("display_name_normalized"),
                                                         p.get("real_name_normalized")) if v}


def find_dot(client, name_or_id):
    """Dot's user record, by member ID or by its name as Slack shows it. Raises SlackError when there's no
    match or more than one."""
    wanted = name_or_id.strip()
    if MEMBER_ID.match(wanted):
        return client.call("users.info", user=wanted)["user"]
    found, cursor = [], None
    for _ in range(USER_PAGES):
        data = client.call("users.list", limit=200, cursor=cursor)
        found += [u for u in data.get("members", []) if not u.get("deleted") and _matches(u, wanted)]
        cursor = (data.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            break
    if not found:
        raise SlackError("dot_not_found", f"No one named “{wanted}” in this workspace. In Slack, open Dot's "
                                          "profile, choose ⋯ → Copy member ID, and paste that ID instead.")
    if len(found) > 1:
        ids = ", ".join(u["id"] for u in found[:5])
        raise SlackError("dot_ambiguous", f"Several members are named “{wanted}” ({ids}). Paste Dot's member ID "
                                          "instead (Dot's profile → ⋯ → Copy member ID).")
    return found[0]


def verify(client, name_or_id=DOT_NAME):
    """Checks the token and finds the DM with Dot. Returns a Destination (mode auto or manual). Raises
    SlackError with a plain explanation when the token can't be used at all."""
    if client.token.startswith("xoxb-"):
        raise SlackError("bot_token", "This is a bot token. A bot can only post in its own DMs, not in your DM "
                                      "with Dot. Use the User OAuth Token (it starts with xoxp-).")
    if not client.token.startswith("xoxp-"):
        raise SlackError("token_format", "Paste the User OAuth Token from your Slack app; it starts with xoxp-.")
    me = client.call("auth.test")
    missing = [s for s in ("users:read", "im:write") if client.scopes is not None and s not in client.scopes]
    if missing:
        raise SlackError("missing_scope", "The token lacks the user scopes " + ", ".join(missing) + ". Add them "
                         "under OAuth & Permissions → User Token Scopes, reinstall the app and paste the new token.")
    dot = find_dot(client, name_or_id)
    if dot["id"] == me["user_id"]:
        raise SlackError("dot_is_you", "That name belongs to you, not to Dot.")
    channel = client.call("conversations.open", users=dot["id"], return_im="true")["channel"]
    channel_id = channel["id"] if isinstance(channel, dict) else str(channel)
    if not channel_id.startswith("D"):
        raise SlackError("not_a_dm", "Slack didn't return a direct message with Dot.")
    can_post = client.scopes is None or "chat:write" in client.scopes
    profile = dot.get("profile") or {}
    return Destination(team_id=me["team_id"], team_name=me.get("team", ""), user_id=me["user_id"],
                       user_name=me.get("user", ""), dot_id=dot["id"],
                       dot_name=profile.get("display_name") or dot.get("name") or dot.get("real_name") or dot["id"],
                       channel_id=channel_id, mode="auto" if can_post else "manual")


# ---------------------------------------------------------------- sending

def post(client, dest, text):
    """Posts `text` once to the saved DM. Returns the message timestamp (Slack's confirmation).
    Raises SlackError (not sent), or DeliveryUnknown (maybe sent)."""
    text = (text or "").strip()
    if not text:
        raise SlackError("empty", "There's nothing to send.")
    if len(text) > MAX_CHARS:
        raise SlackError("too_long", f"Slack messages from here are limited to {MAX_CHARS} characters.")
    me = client.call("auth.test")                   # the token still belongs to the verified person and team
    if me.get("user_id") != dest.user_id or me.get("team_id") != dest.team_id:
        raise SlackError("identity_changed", "The saved token now belongs to someone else or another workspace. "
                                             "Set up Send to Dot again.")
    data = client.call("chat.postMessage", sends=True, channel=dest.channel_id, text=text, unfurl_links="false",
                       unfurl_media="false")
    if data.get("channel") != dest.channel_id or not data.get("ts"):
        raise DeliveryUnknown("Slack's answer didn't confirm the DM with Dot")
    return data["ts"]


def conversation_link(dest):
    """Opens the DM in Slack Desktop (a slack:// deep link)."""
    if dest.channel_id:
        return f"slack://channel?team={dest.team_id}&id={dest.channel_id}"
    return f"slack://user?team={dest.team_id}&id={dest.dot_id}"
