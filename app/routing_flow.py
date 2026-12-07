"""Controller part: the router's side of a turn (`app/router.py`).

Before a reply is asked for, `_route` has the local model decide what the message needs besides an answer (a
message for Dot, a change to goals). The answering model (the provider in a remote-assisted session, else the
local model) gets the matching instruction and answers in the fixed format. When the answer arrives,
`_dispatch` stores each part where it belongs: the answer is the reply turn (stored by the caller), proposals
and notices become cards under it that the user confirms, and the message for Dot becomes a card that is sent
to Slack straight away (`DotMixin.send_dot_card`). Changes are applied through `PlanningMixin.accept_proposal`
like any other suggestion, so every one is confirmed by the user and written once.
"""
from app import contexts_repo, goals_repo, matching, router
from app import proposals as proposals_mod


class RoutingMixin:
    # ------------------------------------------------------------------ step 1: route
    def request_catalog(self):
        """Every goal that isn't in Achievements (closed and paused ones too: they can be resumed or deleted),
        with milestones, and every context, labelled for a model. Returns (catalog, goal details)."""
        goals = self.goal_details(goals_repo.list_goals(self.store), notes=0)
        return matching.build_catalog(goals, contexts_repo.list_contexts(self.store)), goals

    def _route_inputs(self, sid, exclude_turn=None):
        """What the router needs, read on the UI thread: the catalog and the last few turns."""
        catalog, goals = self.request_catalog()
        turns = [t for t in (self.turns(sid) if sid else []) if t["id"] != exclude_turn
                 and (t["role"] != "assistant" or t["delivery"] == "reply")]
        recent = [("User" if t["role"] != "assistant" else "Reflection", t["text"]) for t in turns[-4:]]
        return {"catalog": catalog, "goals": goals, "recent": recent}

    def _route(self, text, inputs, token):
        """Runs on the worker. Never fails except when stopped (Cancelled)."""
        return router.route(self.client, self.pref("model"), text, inputs["catalog"], inputs["recent"], token)

    # ------------------------------------------------------------------ step 3: dispatch the parts
    def _dispatch(self, sid, reply_id, output):
        """Runs on the UI thread once the answer is stored as `reply_id`. Returns the number of cards to review
        (a message for Dot isn't one: it is sent, and its result is announced with a dot_result event)."""
        cards = list(output.proposals or []) + list(output.missing or [])
        dot = router.dot_card(output.dot, output.dot_from_request) if output.dot else None
        if dot:
            cards.append(dot)
        if not cards:
            return 0
        ids = proposals_mod.save_chat_proposals(self.conn_for(sid), sid, reply_id, cards)
        if dot:
            try:
                self.send_dot_card(ids[-1], session_id=sid, automatic=True)
            except (ValueError, RuntimeError, OSError):          # e.g. Credential Manager unreadable
                self._dot_card_result(sid, ids[-1], "not_sent", "The message couldn't be sent.")
        return len(cards) - (1 if dot else 0)

    # ------------------------------------------------------------------ cards that aren't changes
    def acknowledge(self, proposal_id):
        """Closes a notice card."""
        self.dismiss_proposal(proposal_id)
