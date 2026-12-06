"""Controller part: requests in the chat to change goals, milestones, notes and contexts.

`app/intent.py` decides what a message asks for; this module gives it the user's goals and contexts, stores
its cards as chat proposals on the user's turn, and handles the cards that are not changes (a choice between
goals or milestones, a notice). Changes are applied through `PlanningMixin.accept_proposal` like any other
suggestion, so every one is confirmed by the user and written once.

In a remote-assisted session the local model still decides what was asked. Only the wording of a new goal or
a goal change is left to the provider, through an APP REQUEST section of the request; when its reply doesn't
include that proposal, a fallback card says so (`filter_reply`).
"""
from app import contexts_repo, goals_repo, intent
from app import proposals as proposals_mod


class ActionsMixin:
    # ------------------------------------------------------------------ inputs for the pipeline
    def request_catalog(self):
        """Every goal that isn't in Achievements (closed and paused ones too: they can be resumed or deleted),
        with milestones, and every context."""
        goals = self.goal_details(goals_repo.list_goals(self.store), notes=0)
        catalog = intent.build_catalog(goals, contexts_repo.list_contexts(self.store))
        return catalog, {g["goal"]["id"]: g for g in goals}

    def _request_inputs(self, text, sid, exclude_turn=None):
        """What the background pipeline needs, or None when the message can't be a request (no model call)."""
        catalog, goals = self.request_catalog()
        if not intent.gate(text, catalog):
            return None
        turns = [t for t in (self.turns(sid) if sid else []) if t["id"] != exclude_turn
                 and (t["role"] != "assistant" or t["delivery"] == "reply")]
        recent = [("User" if t["role"] != "assistant" else "Reflection", t["text"]) for t in turns[-4:]]
        ctx_labels = [lab for lab in (catalog.label_for(c) for c in self.current.context_ids) if lab]
        return {"catalog": catalog, "goals": goals, "recent": recent, "context_labels": ctx_labels}

    def _run_pipeline(self, text, inputs, token, draft_here=lambda r, target_id: True):
        return intent.Pipeline(self.client, self.pref("model")).run(
            text, inputs["catalog"], inputs["goals"], inputs["recent"], token, draft_here, inputs["context_labels"])

    def _store_cards(self, sid, turn_id, cards):
        """Runs on the UI thread. Cards attach to the user's turn and show right under it."""
        if not cards or srepo_session(self, sid) is None:
            return
        proposals_mod.save_chat_proposals(self.conn_for(sid), sid, turn_id,
                                          [{"kind": c["kind"], "payload": c["payload"]} for c in cards])
        self.listener(self._event("requests", sid, {"cards": len(cards)}))

    # ------------------------------------------------------------------ cards that aren't changes
    def acknowledge(self, proposal_id):
        """Closes a notice card."""
        self.dismiss_proposal(proposal_id)

    def choose_option(self, proposal_id, option_id):
        """The user picked the goal or milestone a request meant. Checks it and puts the resulting card in
        place of the choice; a new goal wording or goal change is drafted by the local model in the
        background (a `requests` event follows). Returns {"drafting": bool}."""
        sid = self.current.id
        conn = self.conn_for(sid)
        row = proposals_mod.get_chat_proposal(conn, proposal_id)
        if row is None or row["kind"] != "choose" or row["status"] != "pending":
            raise ValueError("this choice was already made")
        if option_id not in {o["id"] for o in row["payload"]["options"]}:
            raise ValueError("unknown option")
        req = row["payload"]["request"]
        catalog, goals = self.request_catalog()
        label = catalog.label_for(option_id)
        if label is None:
            raise ValueError("that item no longer exists")
        request = intent.Request(req["intent"], label, req.get("title", ""), req.get("text", ""))
        card, needs_draft = intent.check(request, label, catalog, goals)
        proposals_mod.update_chat_proposal(conn, proposal_id, status="accepted")
        if not needs_draft:
            self._store_cards(sid, row["turn_id"], [card] if card else [])
            return {"drafting": False}
        message = next((t["text"] for t in self.turns(sid) if t["id"] == row["turn_id"]), "")
        ctx_labels = [lab for lab in (catalog.label_for(c) for c in self.current.context_ids) if lab]
        model = self.pref("model")

        def work(token):
            try:
                drafted = intent.draft(self.client, model, request, label, message, catalog, token, ctx_labels)
            except intent.ModelError:
                drafted = None
            return drafted or {"kind": "notice", "payload": {
                "title": "Couldn't draft that change",
                "text": f"The local model couldn't write the change ({intent.DESCRIBE[request.intent]}). You can "
                        "make it on the Goals page."}}

        self.jobs.submit(work, lambda c: self._store_cards(sid, row["turn_id"], [c]),
                         lambda exc: self._store_cards(sid, row["turn_id"], [{"kind": "notice", "payload": {
                             "title": "Couldn't draft that change", "text": str(exc)}}]))
        return {"drafting": True}


def srepo_session(ctl, sid):
    return ctl.session(sid) if sid else None


# ---------------------------------------------------------------- remote-assisted sessions

def app_request(plan, labels):
    """The APP REQUEST text for the provider and what its reply is expected to contain, from a plan made
    before the request was built. `labels` are the request's labels. Returns (text, app) where `app` goes
    into the stored outbound record: {"handled": [[kind, id]], "expect": [{kind, ids, fallback}]}."""
    label_of = {v["id"]: lab for lab, v in labels.items()}
    lines, expect, keep_now = [], [], []
    for r, target_id, name_label in plan.drafts:
        what = intent.DESCRIBE[r.intent]
        if r.intent == "goal_add":
            lines.append("The user asked to add a new goal. Include exactly one goal_new proposal for it.")
            expect.append({"kind": "goal_new", "ids": [], "fallback": _fallback(what)})
            continue
        lab = label_of.get(target_id)
        if lab is None:
            keep_now.append(_fallback(what))        # the goal isn't in the request (removed in the preview)
            continue
        lines.append(f"The user asked to {what} ({lab}). Include exactly one goal_update proposal with target {lab} "
                     "that makes the change they asked for, and change nothing else.")
        expect.append({"kind": "goal_update", "ids": [target_id], "fallback": _fallback(what)})
    cards = []
    for card in plan.cards:
        pl = card["payload"]
        if card["kind"] == "choose" and pl["request"]["intent"] == "milestone_met":
            ids = [o["id"] for o in pl["options"] if o["id"] in label_of]
            if ids:                                 # ask the provider which one fits; the choice is the fallback
                lines.append("The user said they finished a milestone, but the app couldn't tell which. If one of "
                             f"{', '.join(label_of[i] for i in ids)} clearly fits what they said, include one "
                             "milestone_status proposal with status met for it; otherwise include none.")
                expect.append({"kind": "milestone_status", "ids": ids, "fallback": card})
                continue
        cards.append(card)
    handled = [list(h) for h in plan.handled]
    shown = [f"{k} for {label_of[i]}" for k, i in plan.handled if i in label_of]
    if shown:
        lines.append("Already handled by the app, so do not propose: " + "; ".join(shown) + ".")
    if lines:
        lines.append("In the reply, mention a requested change in at most one short sentence; the user confirms it "
                     "in the app.")
    return "\n".join(lines), {"handled": handled, "expect": expect}, cards + keep_now


def _fallback(what):
    return {"kind": "notice", "payload": {
        "title": "The change wasn't drafted",
        "text": f"The provider's reply didn't include the change you asked for ({what}). Ask again, or make it on "
                "the Goals page."}}


def _target(p):
    pl = p["payload"]
    return pl.get("milestone_id") or pl.get("goal_id") or pl.get("context_id")


def filter_reply(props, app):
    """Keeps a provider's proposals that don't repeat what the app already handled, at most one per expected
    change, and returns the fallback cards for expected changes the reply left out."""
    if not app:
        return props, []
    handled = {tuple(h) for h in app.get("handled", [])}
    expect = app.get("expect", [])
    met, kept = set(), []
    for p in props:
        target = _target(p)
        if (p["kind"], target) in handled or (p["kind"] == "goal_update" and ("goal_update", target) in handled):
            continue
        hit = next((i for i, e in enumerate(expect) if e["kind"] == p["kind"]
                    and (not e["ids"] or target in e["ids"])), None)
        if hit is not None:
            if hit in met:
                continue                            # one proposal per expected change
            met.add(hit)
        kept.append(p)
    return kept, [e["fallback"] for i, e in enumerate(expect) if i not in met]
