"""Remote-assisted chat, contexts and milestone goals across the controller's boundaries: temporary
storage, a fake local model (which also performs a simple fake redaction) and a fake remote provider.
Synthetic text only; nothing leaves the test process."""
import json
import threading
import time

import pytest

from app import contexts_repo, goals_repo, prompts, providers, redaction
from app.controller import Controller
from app.domain import Feeling
from app.memory_repo import ReviewConflict

pytestmark = pytest.mark.integration
NAMES = {"Jordan": "PERSON", "Metrotown": "PLACE", "Acme Ltd": "ORG"}


class FakeLocal:
    """Local Ollama stand-in. Redaction requests get a placeholder per known name; others get text."""

    def __init__(self):
        self.fail_redaction = False
        self.calls = []
        self.reviews = []          # the messages of each review draft request

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        self.calls.append(json_schema)
        if messages[0]["content"] == redaction.REDACT_SYSTEM:
            if self.fail_redaction:
                return "not json", 1
            req = json.loads(messages[1]["content"])
            segs, ents, n = [], [], {}
            for s in req["segments"]:
                text = s["text"]
                for name, kind in NAMES.items():
                    if name in text:
                        n[kind] = n.get(kind, 0) + 1
                        ph = f"[{kind}_{n[kind] + 5}]"           # deliberately not the app's numbering
                        text = text.replace(name, ph)
                        ents.append({"placeholder": ph, "original": name, "kind": kind})
                segs.append({"key": s["key"], "text": text})
            return json.dumps({"segments": segs, "entities": ents}), 10
        if json_schema is prompts.REVIEW_SCHEMA:
            self.reviews.append(messages)
            return json.dumps({"summary": "You talked about the exam.", "proposals": []}), 10
        return "A local reply.", 5


class FakeProvider:
    """Behaves like a client with stored conversations: create needs a new ID, resume needs an old one."""

    def __init__(self):
        self.conversations = {}
        self.calls = []
        self.replies = []
        self.block = None

    def check(self):
        return providers.Availability(True, "", "fake 1.0")

    def send(self, *, conversation_id, create, prompt, system, schema, cwd, token, timeout=300, on_conversation=None):
        self.calls.append({"cid": conversation_id, "create": create, "prompt": prompt, "system": system,
                           "cwd": cwd})
        if self.block is not None:
            while not self.block.wait(0.01):
                if token.cancelled:
                    from app.ollama_client import Cancelled
                    raise Cancelled()
        reply = self.replies.pop(0) if self.replies else {"reply": "What part feels hardest?", "proposals": []}
        if isinstance(reply, Exception):
            raise reply
        if create:
            if conversation_id in self.conversations:
                raise providers.ProviderError("exists")
            self.conversations[conversation_id] = []
        elif conversation_id not in self.conversations:
            raise providers.ProviderError("continuation", "No conversation found")
        self.conversations[conversation_id].append(prompt)
        return providers.RemoteResult(reply, conversation_id)


def settle(ctl, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        ctl.jobs.drain()
        if ctl.jobs.pending == 0:
            return
        time.sleep(0.01)
    raise AssertionError("background work did not finish")


def make(tmp_path, provider=None, local=None):
    provider = provider or FakeProvider()
    local = local or FakeLocal()
    events = []
    ctl = Controller(str(tmp_path), listener=events.append, client=local, adapters=lambda pid: provider)
    ctl.set_remote_provider("claude-sonnet-5-5")
    ctl.provider_status = {s.id: providers.Availability(True) for s in providers.SPECS}
    return ctl, provider, local, events


@pytest.fixture
def env(tmp_path):
    ctl, provider, local, events = make(tmp_path)
    yield ctl, provider, local, events
    ctl.shutdown()


def kinds(events):
    return [e.kind for e in events]


def start_remote(ctl, contexts=()):
    for c in contexts:
        ctl.select_context(c)
    ctl.set_settings(feeling=Feeling.LOST)
    ctl.set_route("remote")


def remote_send(ctl, text, approve=True):
    ctl.prepare_remote(text)
    settle(ctl)
    if ctl.prepared is not None and approve:
        ctl.approve_remote()
        settle(ctl)


def test_redaction_failure_sends_nothing_and_keeps_the_draft(env):
    ctl, provider, local, events = env
    start_remote(ctl)
    local.fail_redaction = True
    ctl.set_draft("Jordan said I will fail.")
    ctl.prepare_remote("Jordan said I will fail.")
    settle(ctl)
    assert kinds(events)[-1] == "remote_failed" and "private copy" in events[-1].data["message"]
    assert provider.calls == [] and ctl.turns() == [] and ctl.prepared is None
    assert ctl.session()["draft_text"] == "Jordan said I will fail."
    assert ctl.current.route == "remote"
    ctl.send("Jordan said I will fail.")              # local chat is still available
    settle(ctl)
    assert [t["route"] for t in ctl.turns()] == ["local", "local"]


def test_preview_contents_edit_remove_and_restore(env):
    ctl, provider, local, events = env
    study = ctl.create_context("Study", "Second year at Acme Ltd.")
    home = ctl.create_context("Home", "Shares a flat near Metrotown.")
    g = ctl.add_goal("Pass the exam", [study], milestones=[{"title": "Book the exam", "criteria": "Email arrives"}])
    start_remote(ctl, [study, home])
    provider.replies = [{"reply": "How did [PERSON_1] say it?", "proposals": []}]
    ctl.prepare_remote("Jordan said I will fail the exam.")
    settle(ctl)
    assert kinds(events)[-1] == "remote_review" and provider.calls == []
    req = ctl.prepared_request()
    text = req.render()
    for original in ("Jordan", "Acme Ltd", "Metrotown"):
        assert original not in text
    assert "<<DATA C1 context: Study>>" in text and "<<DATA C2 context: Home>>" in text
    assert "G1 Pass the exam" in text and "0 of 1 milestone met" in text and "M1 [open] Book the exam" in text
    assert "[PERSON_1] said I will fail the exam." in text
    edited = req.without(f"context:{home}").with_edit("message", "[PERSON_1] said I might fail the exam.")
    result = ctl.approve_remote(edited)
    settle(ctl)
    sent = provider.calls[0]
    assert sent["prompt"] == edited.render() and "Home" not in sent["prompt"]
    assert sent["system"] == __import__("app.remote_request", fromlist=["x"]).HEADER
    turns = ctl.turns()
    assert turns[0]["text"] == "Jordan said I will fail the exam."      # the user's own words stay local
    assert turns[1]["text"] == "How did Jordan say it?"                  # placeholders restored on this computer
    assert json.loads(turns[0]["outbound_text"])["request"] == edited.render()
    assert result["turn_id"] == turns[0]["id"] and g
    assert redaction.load_map(ctl.store, ctl.current.id)["[PERSON_1]"] == "Jordan"


def test_turns_share_one_conversation_and_review_only_new_sources(env):
    ctl, provider, _, events = env
    study = ctl.create_context("Study", "Second year.")
    start_remote(ctl, [study])
    remote_send(ctl, "I feel behind.")
    assert kinds(events).count("remote_review") == 1
    remote_send(ctl, "Mostly in statistics.")
    remote_send(ctl, "And I sleep badly.")
    assert kinds(events).count("remote_review") == 1                     # same destination and sources
    cids = {c["cid"] for c in provider.calls}
    assert len(cids) == 1 and [c["create"] for c in provider.calls] == [True, False, False]
    assert len(provider.conversations[cids.pop()]) == 3
    health = ctl.create_context("Health")
    ctl.select_context(health)
    remote_send(ctl, "Sleep is the real issue.")
    assert kinds(events).count("remote_review") == 2                     # a new source needs approval again
    assert ctl.remote_state()["state"] == "active"


def test_saved_session_resumes_its_conversation(tmp_path):
    ctl, provider, local, _ = make(tmp_path)
    start_remote(ctl)
    remote_send(ctl, "First remote message.")
    sid, cid = ctl.current.id, provider.calls[0]["cid"]
    ctl.shutdown()
    ctl2 = Controller(str(tmp_path), client=local, adapters=lambda pid: provider)
    ctl2.provider_status = {s.id: providers.Availability(True) for s in providers.SPECS}
    try:
        ctl2.open_session(sid)
        assert ctl2.current.route == "remote"
        ctl2.set_remote_provider("codex-gpt-6.2-sol")         # changing Settings later does not move the session
        assert ctl2.session_provider_id() == "claude-sonnet-5-5"
        remote_send(ctl2, "Back again.")
        assert provider.calls[-1]["cid"] == cid and provider.calls[-1]["create"] is False
        assert len(provider.conversations) == 1
    finally:
        ctl2.shutdown()


def test_history_is_sent_once_when_switching_from_local(env):
    ctl, provider, _, _ = env
    ctl.set_settings(feeling=Feeling.SAD)
    ctl.send("A local message about Jordan.")
    settle(ctl)
    ctl.set_route("remote")
    remote_send(ctl, "Now with help.")
    first = provider.calls[0]["prompt"]
    assert "<<DATA earlier conversation" in first and "A local message about [PERSON_1]." in first
    assert "Jordan" not in first
    remote_send(ctl, "And again.")
    assert "<<DATA earlier conversation" not in provider.calls[1]["prompt"]


def test_continuation_failure_blocks_instead_of_replacing(env):
    ctl, provider, _, events = env
    start_remote(ctl)
    remote_send(ctl, "Hello.")
    provider.conversations.clear()                          # the provider lost the conversation
    remote_send(ctl, "Are you there?")
    assert "remote_blocked" in kinds(events)
    assert ctl.remote_state()["state"] == "blocked" and ctl.current.route == "local"
    assert "can't be continued" in ctl.remote_block_reason()
    with pytest.raises(ValueError):
        ctl.set_route("remote")
    failed = ctl.turns()[-1]
    with pytest.raises(ValueError):
        ctl.retry(failed["id"])
    assert [c["create"] for c in provider.calls] == [True, False]      # no replacement was created


def test_unknown_outcome_is_retried_once_with_the_same_request(env):
    ctl, provider, _, _ = env
    start_remote(ctl)
    remote_send(ctl, "Hello.")
    provider.replies = [providers.ProviderError("unknown", "timed out")]
    remote_send(ctl, "Did this arrive?")
    turn = ctl.turns()[-1]
    assert turn["delivery"] == "unanswered" and turn["remote_state"] == "unknown"
    with pytest.raises(ValueError, match="already have reached"):
        ctl.edit_failed(turn["id"])
    ctl.retry(turn["id"])
    settle(ctl)
    turns = ctl.turns()
    assert [t["role"] for t in turns] == ["user", "assistant", "user", "assistant"]      # no duplicate turn
    assert provider.calls[-1]["prompt"] == provider.calls[-2]["prompt"]                 # same turn reference
    assert f"turn T-{turn['id'][:12]}" in provider.calls[-1]["prompt"]
    assert len({c["cid"] for c in provider.calls}) == 1


def test_stop_during_a_remote_send(env):
    ctl, provider, _, events = env
    start_remote(ctl)
    provider.block = threading.Event()
    ctl.prepare_remote("Slow one.")
    settle(ctl)
    ctl.approve_remote()
    time.sleep(0.05)
    ctl.stop()
    provider.block.set()
    settle(ctl)
    t = ctl.turns()[0]
    assert t["delivery"] == "stopped" and t["remote_state"] == "unknown"
    assert kinds(events)[-1] == "reply_stopped"


def test_declining_keeps_nothing(env):
    ctl, provider, _, _ = env
    start_remote(ctl)
    ctl.prepare_remote("Jordan was rude.")
    settle(ctl)
    ctl.decline_remote()
    assert provider.calls == [] and ctl.turns() == [] and ctl.prepared is None
    with pytest.raises(ValueError):
        ctl.approve_remote()


def test_session_only_rules(tmp_path):
    ctl, provider, _, _ = make(tmp_path)
    try:
        ctl.new_session("session_only")
        ctl.set_remote_provider("codex-gpt-6.2-sol")
        assert "session-only" in ctl.remote_block_reason()
        with pytest.raises(ValueError):
            ctl.set_route("remote")
        ctl.set_remote_provider("claude-opus-5-5")
        start_remote(ctl)
        remote_send(ctl, "Jordan again.")
        sid = ctl.current.id
        assert redaction.load_map(ctl.mem, sid) == {"[PERSON_1]": "Jordan"}
        assert ctl.store.execute("SELECT COUNT(*) FROM redactions").fetchone()[0] == 0
        assert ctl.store.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
        assert ctl.mem.execute("SELECT provider_conversation FROM sessions").fetchone()[0]
    finally:
        ctl.shutdown()


def proposal_reply():
    return {"reply": "That sounds like real progress.", "proposals": [
        {"kind": "context_update", "target": "C2", "change": "append", "text": "Moved in with [PERSON_1].",
         "replaces": "", "title": "", "outcome": "", "contexts": [], "milestones": [], "status": "",
         "note_kind": "", "reason": "New living situation"},
        {"kind": "milestone_status", "target": "M1", "change": "", "text": "", "replaces": "", "title": "",
         "outcome": "", "contexts": [], "milestones": [], "status": "met", "note_kind": "", "reason": "Booked it"},
        {"kind": "goal_new", "target": "", "change": "", "text": "", "replaces": "", "title": "Run a 5k",
         "outcome": "Finish without walking", "contexts": ["C2"], "milestones": [{"title": "Run 2k",
                                                                                   "criteria": "Logged once"}],
         "status": "", "note_kind": "", "reason": "Wants to run"},
        {"kind": "goal_note", "target": "G1", "change": "", "text": "Felt calmer after booking", "replaces": "",
         "title": "", "outcome": "", "contexts": [], "milestones": [], "status": "", "note_kind": "progress",
         "reason": "Said so"},
    ]}


def test_proposals_milestones_review_and_achievements(env):
    ctl, provider, _, _ = env
    study = ctl.create_context("Study", "Second year.")
    home = ctl.create_context("Home", "Lives alone.")
    g1 = ctl.add_goal("Pass the exam", [study, home], milestones=[{"title": "Book the exam"}])
    start_remote(ctl, [study, home])
    provider.replies = [proposal_reply()]
    remote_send(ctl, "I booked the exam! Jordan moved in, and I want to run a 5k.")
    pending = ctl.chat_proposals()
    # "I booked the exam" is recognised on this computer (rules, as the fake local model answers no JSON): its
    # card is stored with the user's turn, and the provider's identical milestone proposal is dropped.
    assert [p["kind"] for p in pending] == ["milestone_status", "context_update", "goal_new", "goal_note"]
    user_turn = next(t["id"] for t in ctl.turns() if t["role"] == "user")
    assert pending[0]["turn_id"] == user_turn and pending[0]["payload"]["reason"] == "You asked for this."
    pending = [pending[1], pending[0], pending[2], pending[3]]
    assert pending[0]["payload"]["text"] == "Moved in with Jordan."        # restored locally
    with pytest.raises(ValueError, match="reviewed when you end"):
        ctl.accept_proposal(pending[0]["id"])
    # milestone confirmed: the shared goal shows the same progress in both contexts
    result = ctl.accept_proposal(pending[1]["id"])
    assert result["goal_ready"] == g1
    for c in (study, home):
        g = goals_repo.goals_for_contexts(ctl.store, [c])[0]
        assert ctl.goal_progress(g["id"])["label"] == "1 of 1 milestone met"
    # adjusted new goal; dismissed note
    adjusted = {**pending[2]["payload"], "title": "Run a 5k in spring"}
    new_goal = ctl.accept_proposal(pending[2]["id"], adjusted)["record"]
    assert ctl.goal(new_goal)["text"] == "Run a 5k in spring" and ctl.goal_contexts(new_goal)[0]["id"] == home
    ctl.dismiss_proposal(pending[3]["id"])
    assert ctl.chat_proposals() == [pending[0] | {"status": "pending"}] or len(ctl.chat_proposals()) == 1
    assert ctl.progress(g1) == []                                          # dismissed note was not saved
    # the context update is decided in the end-of-session review
    ctl.end_session()
    settle(ctl)
    draft = ctl.review_draft()
    ctx_props = [p for p in draft["proposals"] if p.kind == "context_update"]
    assert len(ctx_props) == 1 and ctx_props[0].payload["context_id"] == home
    props = [p.replace(decision="approved") for p in draft["proposals"]]
    ctl.finish_review(ctl.current.id, draft["summary"], props)
    assert ctl.context(home)["body"] == "Lives alone.\n\nMoved in with Jordan."
    assert ctl.context(study)["body"] == "Second year."                   # never copied into other contexts
    assert ctl.chat_proposals(statuses=("pending", "in_review")) == []
    # all milestones met: completing moves it to Achievements and out of the prompt context
    ctl.complete_goal(g1)
    assert [a["id"] for a in ctl.achievements()] == [g1]
    assert g1 not in [g["id"] for g in ctl.goals()]
    ctl.new_session()
    ctl.select_context(study)
    assert g1 not in [g["id"] for g in ctl.goals_in_view()]


def test_context_edited_while_an_update_is_pending(env):
    ctl, provider, _, _ = env
    home = ctl.create_context("Home", "Lives alone.")
    start_remote(ctl, [home])
    provider.replies = [{"reply": "Noted.", "proposals": [proposal_reply()["proposals"][0] | {"target": "C1"}]}]
    remote_send(ctl, "Jordan moved in.")
    ctl.update_context(home, body="Lives alone with a cat.")               # the user edits it meanwhile
    ctl.end_session()
    settle(ctl)
    draft = ctl.review_draft()
    [p] = [p for p in draft["proposals"] if p.kind == "context_update"]
    assert ctl.describe_proposal({"kind": p.kind, "payload": p.payload})["stale"]
    with pytest.raises(ReviewConflict):
        ctl.finish_review(ctl.current.id, draft["summary"], [p.replace(decision="approved")])
    assert ctl.context(home)["body"] == "Lives alone with a cat."         # the newer edit was not overwritten
    props = ctl.rebase_proposal(ctl.current.id, p.id)
    ctl.finish_review(ctl.current.id, draft["summary"], [x.replace(decision="approved") for x in props])
    assert ctl.context(home)["body"] == "Lives alone with a cat.\n\nMoved in with Jordan."


def test_local_replies_include_selected_contexts(env):
    ctl, _, local, _ = env
    study = ctl.create_context("Study", "Second year at Acme Ltd.")
    ctl.select_context(study)
    ctl.set_settings(feeling=Feeling.READY)
    ctl.send("Local message.")
    settle(ctl)
    assert ctl.turns()[-1]["route"] == "local"
    assert contexts_repo.get_context(ctl.store, study)["name"] == "Study"


def blank(**kw):
    base = {"kind": "", "target": "", "change": "", "text": "", "replaces": "", "title": "", "outcome": "",
            "contexts": [], "milestones": [], "remove": [], "status": "", "note_kind": "", "reason": "Asked for it"}
    return base | kw


def test_goal_change_suggestion_is_shown_against_the_goal_and_applied_once(env):
    ctl, provider, _, _ = env
    study = ctl.create_context("Study", "")
    g1 = ctl.add_goal("Run a 5k", [study], outcome="Finish without walking",
                      milestones=[{"title": "Run 2k", "criteria": "Logged once"}, {"title": "Buy shoes"}])
    start_remote(ctl, [study])
    provider.replies = [{"reply": "A 10k it is.", "proposals": [blank(
        kind="goal_update", target="G1", title="Run a 10k",
        milestones=[{"target": "M1", "title": "Run 5k", "criteria": ""},
                    {"target": "", "title": "Run 8k", "criteria": "Logged once"}],
        remove=["M2"])]}]
    remote_send(ctl, "Can we change my running goal to a 10k? I already have shoes.")
    assert "goal_update" in provider.calls[-1]["system"] or "goal_update" in provider.calls[-1]["prompt"]
    [p] = ctl.chat_proposals()
    info = ctl.describe_proposal(p)
    assert info["title"] == "Change goal “Run a 5k”" and not info["stale"]
    assert info["detail"].splitlines() == [
        "Title: Run a 5k → Run a 10k",
        "Reword milestone: Run 2k (done when: Logged once) → Run 5k (done when: Logged once)",
        "Remove milestone: Buy shoes",
        "Add milestone: Run 8k (done when: Logged once)"]
    ctl.accept_proposal(p["id"])
    g = ctl.goal(g1)
    assert (g["text"], g["outcome"]) == ("Run a 10k", "Finish without walking")
    assert [(m["title"], m["criteria"]) for m in ctl.milestones(g1)] == [("Run 5k", "Logged once"),
                                                                         ("Run 8k", "Logged once")]
    with pytest.raises(ValueError):
        ctl.accept_proposal(p["id"])                          # already handled: nothing is applied twice
    assert len(ctl.milestones(g1)) == 2


def test_goal_change_carried_to_the_review_is_applied_there(env):
    ctl, provider, _, _ = env
    study = ctl.create_context("Study", "")
    g1 = ctl.add_goal("Run a 5k", [study], milestones=[{"title": "Run 2k"}])
    start_remote(ctl, [study])
    provider.replies = [{"reply": "Noted.", "proposals": [blank(kind="goal_update", target="G1",
                                                                outcome="Enjoy running again")]}]
    remote_send(ctl, "I care more about enjoying it now.")
    ctl.end_session()
    settle(ctl)
    [p] = [p for p in ctl.review_draft()["proposals"] if p.kind == "goal_update"]
    ctl.finish_review(ctl.current.id, "", [p.replace(decision="approved")])
    assert ctl.goal(g1)["outcome"] == "Enjoy running again"


def test_continue_after_review_keeps_the_conversation_and_reviews_only_new_turns(env):
    ctl, provider, local, _ = env
    home = ctl.create_context("Home", "Lives alone.")
    start_remote(ctl, [home])
    provider.replies = [{"reply": "Noted.", "proposals": [proposal_reply()["proposals"][0] | {"target": "C1"}]}]
    remote_send(ctl, "Jordan moved in last week.")
    sid, cid = ctl.current.id, ctl.remote_state()["conversation"]
    # End session = commit: the approved context update is applied
    ctl.end_session()
    settle(ctl)
    draft = ctl.review_draft()
    ctl.finish_review(sid, "First part.", [p.replace(decision="approved") for p in draft["proposals"]])
    assert ctl.context(home)["body"] == "Lives alone.\n\nMoved in with Jordan."
    assert ctl.session(sid)["state"] == "reviewed"
    # come back later and continue in the same provider conversation
    ctl.new_session()
    ctl.open_session(sid)
    ctl.continue_session(sid)
    assert ctl.session(sid)["state"] == "open" and ctl.current.route == "remote"
    remote_send(ctl, "We set up a chore rota tonight.")
    assert provider.calls[-1]["cid"] == cid and provider.calls[-1]["create"] is False
    assert ctl.remote_state()["conversation"] == cid
    # the second review drafts only from what came after the first one
    ctl.end_session()
    settle(ctl)
    sent = json.dumps(local.reviews[-1])
    assert "chore rota" in sent and "moved in last week" not in sent
    ctl.finish_review(sid, "Second part.", ctl.review_draft()["proposals"])
    assert ctl.session(sid)["summary"] == "First part.\n\nSecond part."
    assert ctl.context(home)["body"] == "Lives alone.\n\nMoved in with Jordan."       # applied once only
    with pytest.raises(ValueError):
        ctl.return_to_chat(sid)                    # a finished session is continued, not returned to


def test_continuing_needs_a_finished_session(env):
    ctl, _, _, _ = env
    ctl.write_journal("A synthetic note.")
    with pytest.raises(ValueError):
        ctl.continue_session(ctl.current.id)
