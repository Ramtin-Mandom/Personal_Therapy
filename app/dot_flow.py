"""Controller part: messages for Dot (app/slack_dot.py), the user's scheduling assistant in Slack.

A message for Dot starts in the chat: when the user asks for something to be passed to Dot ("I'm tired, put a
rest day on my calendar for Friday"), the router (app/router.py) sees it, the answering model writes the
message in the "dot" part of its answer, and `_dispatch` stores it as a `dot_message` card under the answer
and sends it straight away (`send_dot_card(..., automatic=True)`). The card shows exactly the text that was
sent and how it went. Before Send to Dot is set up, the card waits with its text; the user sets it up and sends
it from the card, or edits or dismisses it.

`send_dot_card(card ID)` posts that text once. Only one send per card runs at a time, and a sent card can't be
sent again, so neither a double-click nor a repeated answer can post twice. The card's state is then one of:
sent (Slack confirmed it and returned the message timestamp), not_sent (Slack refused or was unreachable; the
user may try again), unknown (maybe posted; the user checks Slack and may send again after confirming; never
retried automatically) or handoff (automatic sending isn't allowed for this token or DM: the user pastes the
text in Slack Desktop). A card left in "sending" by a closed app counts as unknown.

The Slack user token lives in Windows Credential Manager; the verified IDs in prefs. Message text is never
logged or put in an error message.
"""
import os

from app import proposals as proposals_mod
from app import slack_dot

TOKEN_NAME = "slack-user-token"
DONE_STATES = ("sent", "unknown", "handoff")     # a send was attempted or handed over: the card is closed


class DotMixin:
    # ------------------------------------------------------------------ setup
    def dot_destination(self):
        """The verified destination, or None before setup."""
        try:
            return slack_dot.Destination.from_json(self.pref("dot_destination"))
        except (TypeError, ValueError):
            return None

    def dot_has_token(self):
        try:
            return bool(self.secrets.get(TOKEN_NAME))
        except OSError:
            return False

    def setup_dot(self, token, name_or_id=slack_dot.DOT_NAME):
        """Checks the token and finds the DM with Dot in the background (event `dot_setup`). The token is
        saved only when the check succeeds."""
        token = (token or "").strip() or (self.secrets.get(TOKEN_NAME) or "")
        if not token:
            raise ValueError("Paste the User OAuth Token first.")
        client = self.slack_factory(token)

        def work(_token):
            return slack_dot.verify(client, name_or_id or slack_dot.DOT_NAME)

        def done(dest):
            self.secrets.set(TOKEN_NAME, token)
            self.set_pref("dot_destination", dest.to_json())
            self.listener(self._event("dot_setup", data={"ok": True, "mode": dest.mode}))

        def failed(exc):
            message = str(exc) if isinstance(exc, slack_dot.SlackError) else "The check couldn't be completed."
            if isinstance(exc, slack_dot.SlackError) and exc.code == "invalid_auth":
                message = "Slack didn't accept this token. Copy the User OAuth Token again."
            self.listener(self._event("dot_setup", data={"ok": False, "message": message}))

        self.jobs.submit(work, done, failed)

    def forget_dot(self):
        self.secrets.delete(TOKEN_NAME)
        self.set_pref("dot_destination", "")

    # ------------------------------------------------------------------ cards
    def dot_card_state(self, card):
        """The state to show for a dot_message card: "", sending, sent, not_sent, unknown or handoff."""
        state = card["payload"].get("state", "")
        if state == "sending" and card["id"] not in self.dot_sending:
            return "unknown"                  # the app closed while it was on its way
        return state

    def _dot_card(self, proposal_id, session_id=None):
        sid = session_id or self.current.id
        row = proposals_mod.get_chat_proposal(self.conn_for(sid), proposal_id) if sid else None
        if row is None or row["kind"] != proposals_mod.DOT_KIND:
            raise ValueError("This message for Dot no longer exists.")
        return sid, row

    def edit_dot_card(self, proposal_id, text):
        """Replaces the text to send. Only before it was sent."""
        sid, row = self._dot_card(proposal_id)
        text = (text or "").strip()
        if not text:
            raise ValueError("There's nothing to send.")
        if row["status"] != "pending" or self.dot_card_state(row) in ("sending",) + DONE_STATES:
            raise ValueError("This message was already sent.")
        proposals_mod.update_chat_proposal(self.conn_for(sid), proposal_id,
                                           payload={**row["payload"], "text": text[:4000], "edited": True})

    def send_dot_card(self, proposal_id, again=False, session_id=None, automatic=False):
        """Posts the card's text once. Returns "sending" or "handoff" (manual mode). Raises RuntimeError while
        this card is being sent and ValueError when it was sent already; `again` (after the user confirmed)
        allows a second send only when delivery was unknown. `automatic`: the card was just made from an answer;
        before setup it waits (returns "setup") instead of raising, and a missing token marks it not sent."""
        sid, row = self._dot_card(proposal_id, session_id)
        if proposal_id in self.dot_sending:
            raise RuntimeError("Already sending this message.")
        state = self.dot_card_state(row)
        if state == "sent" or (state in DONE_STATES and not (again and state == "unknown")):
            raise ValueError("This message was already sent. Ask again in the chat to send another one.")
        if row["status"] == "dismissed":
            raise ValueError("This message was dismissed.")
        text = (row["payload"].get("text") or "").strip()
        if not text:
            raise ValueError("There's nothing to send.")
        dest = self.dot_destination()
        if dest is None:
            if automatic:
                return "setup"
            raise ValueError("Set up Send to Dot in Settings first.")
        if dest.mode != "auto":
            self._dot_card_result(sid, proposal_id, "handoff", "")
            return "handoff"
        token = self.secrets.get(TOKEN_NAME)
        if not token:
            missing = "The Slack token is missing. Set up Send to Dot again in Settings."
            if automatic:
                self._dot_card_result(sid, proposal_id, "not_sent", missing)
                return "not_sent"
            raise ValueError(missing)
        client = self.slack_factory(token)
        self.dot_sending.add(proposal_id)          # from here on a second click is refused
        proposals_mod.update_chat_proposal(self.conn_for(sid), proposal_id,
                                           payload={**row["payload"], "state": "sending", "message": ""})

        def work(_token):
            return slack_dot.post(client, dest, text)

        def done(ts):
            self.dot_sending.discard(proposal_id)
            self._dot_card_result(sid, proposal_id, "sent", "", ts)

        def failed(exc):
            self.dot_sending.discard(proposal_id)
            if isinstance(exc, slack_dot.DeliveryUnknown):
                self._dot_card_result(sid, proposal_id, "unknown", str(exc))
            elif isinstance(exc, slack_dot.SlackError) and exc.handoff:
                self._dot_card_result(sid, proposal_id, "handoff",
                                      f"Slack doesn't allow sending automatically here ({exc.code}).")
            else:                                  # certainly not sent: the user may try again
                message = str(exc) if isinstance(exc, slack_dot.SlackError) else "The message couldn't be sent."
                self._dot_card_result(sid, proposal_id, "not_sent", message)

        self.jobs.submit(work, done, failed)
        return "sending"

    def _dot_card_result(self, sid, proposal_id, state, message, ts=""):
        conn = self.conn_for(sid)
        row = proposals_mod.get_chat_proposal(conn, proposal_id)
        if row is None:                            # the session was deleted meanwhile
            return
        payload = {**row["payload"], "state": state, "message": message, "ts": ts}
        proposals_mod.update_chat_proposal(conn, proposal_id, payload=payload,
                                           status="accepted" if state in DONE_STATES else None)
        self.listener(self._event("dot_result", sid, {"proposal_id": proposal_id, "state": state,
                                                      "message": message}))

    def open_dot_conversation(self):
        """Opens the DM with Dot in Slack Desktop. Opening it doesn't send anything."""
        dest = self.dot_destination()
        if dest is None:
            raise ValueError("Set up Send to Dot in Settings first.")
        self.url_opener(slack_dot.conversation_link(dest))


def open_url(url):
    os.startfile(url)              # Windows hands slack:// links to Slack Desktop
