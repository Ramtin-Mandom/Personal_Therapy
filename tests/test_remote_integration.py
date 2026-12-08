"""Remote-assisted chat, contexts and milestone goals across the controller's boundaries: temporary
storage, a fake local model (which also routes each message) and a fake remote provider. Synthetic text only;
nothing leaves the test process."""
import json
import threading
import time

import pytest

from app import contexts_repo, goals_repo, providers, router, session_commit
from app.controller import Controller
from app.domain import Feeling
from app.ollama_client import ModelError

pytestmark = pytest.mark.integration


def quoted(route, messages):
    """A scripted route as the real router answers: True becomes the user's whole message as the quote."""
    message = messages[1]["content"].rsplit("<<", 1)[1].rsplit(">>", 1)[0]
    return json.dumps({k: (message if v is True else (v or "")) for k, v in route.items()})


class FakeLocal:
    """Local Ollama stand-in. Routing requests get `route`; commit requests get `commit`; others get text."""

    def __init__(self):
        self.route = {"dot": False, "goals": False}
        self.fail_route = False
        self.calls = []
        self.routed = []           # the messages of each routing request
        self.reviews = []          # the messages of each end-of-session commit request
        self.commit = {"summary": "You talked about the exam.", "contexts": [], "goals": []}

    def list_models(self):
        return ["qwen3.5:9b"]

    def chat(self, model, messages, num_predict, token, json_schema=None, **kw):
        self.calls.append(json_schema)
        if messages[0]["content"] == router.ROUTE_SYSTEM:
            self.routed.append(messages)
            if self.fail_route:
                raise ModelError("unavailable", "the local model runner is not running")
            return quoted(self.route, messages), 5
        if json_schema is session_commit.COMMIT_SCHEMA:
            self.reviews.append(messages)
            answer = self.commit(messages) if callable(self.commit) else self.commit
            return json.dumps(answer), 10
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

    def send(self, *, conversation_id, create, prompt, system, schema, cwd, token, timeout=300, on_conversation=None,
             web_search=False, effort=None):
        self.calls.append({"cid": conversation_id, "create": create, "prompt": prompt, "system": system,
                           "cwd": cwd, "schema": schema, "web_search": web_search})
        if self.block is not None:
            while not self.block.wait(0.01):
                if token.cancelled:
                    from app.ollama_client import Cancelled
                    raise Cancelled()
        reply = self.replies.pop(0) if self.replies else {"answer": "What part feels hardest?", "dot": "",
                                                          "proposals": []}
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


def test_remote_chat_works_when_the_local_model_cannot_route(env):
    ctl, provider, local, events = env
    start_remote(ctl)
    local.fail_route = True
    remote_send(ctl, "I feel behind this week.")              # needs no routing: no model call at all
    assert local.routed == [] and len(provider.calls) == 1
    remote_send(ctl, "Can you add a milestone to my goal?")   # the local model is down: the rules route it
    assert len(local.routed) == 1 and "APP REQUEST" in provider.calls[-1]["prompt"]
    assert [t["role"] for t in ctl.turns()] == ["user", "assistant"] * 2


def test_preview_contents_edit_remove_and_send_as_written(env):
    ctl, provider, local, events = env
    study = ctl.create_context("Study", "Second year at Acme Ltd.")
    home = ctl.create_context("Home", "Shares a flat near Metrotown.")
    g = ctl.add_goal("Pass the exam", [study], milestones=[{"title": "Book the exam", "criteria": "Email arrives"}])
    start_remote(ctl, [study, home])
    provider.replies = [{"answer": "How did Jordan say it?", "dot": "", "proposals": []}]
    ctl.prepare_remote("Jordan said I will fail the exam.")
    settle(ctl)
    assert kinds(events)[-1] == "remote_review" and provider.calls == []
    req = ctl.prepared_request()
    text = req.render()
    for original in ("Jordan said I will fail the exam.", "Acme Ltd", "Metrotown"):
        assert original in text                                         # names are not hidden
    assert "<<DATA C1 context: Study>>" in text and "<<DATA C2 context: Home>>" in text
    assert "G1 Pass the exam" in text and "0 of 1 milestone met" in text and "M1 [open] Book the exam" in text
    assert "APP REQUEST" not in text                                    # plain talk: nothing extra to ask for
    edited = req.without(f"context:{home}").with_edit("message", "Jordan said I might fail the exam.")
    result = ctl.approve_remote(edited)
    settle(ctl)
    sent = provider.calls[0]
    assert sent["prompt"] == edited.render() and "Home" not in sent["prompt"]
    assert sent["system"] == __import__("app.remote_request", fromlist=["x"]).HEADER
    assert sent["web_search"] is True and sent["schema"] is not None     # formal turns may search the web too
    turns = ctl.turns()
    assert turns[0]["text"] == "Jordan said I will fail the exam."      # the user's own turn as they wrote it
    assert turns[1]["text"] == "How did Jordan say it?"
    assert json.loads(turns[0]["outbound_text"])["request"] == edited.render()
    assert json.loads(turns[0]["outbound_text"])["app"]["route"] == {"dot": False, "goals": False, "source": "model",
                                                                     "dot_request": "", "goals_request": ""}
    assert result["turn_id"] == turns[0]["id"] and g
    assert ctl.store.execute("SELECT COUNT(*) FROM redactions").fetchone()[0] == 0


def test_a_goal_request_gets_every_goal_and_an_app_request(env):
    ctl, provider, local, _ = env
    study = ctl.create_context("Study", "")
    goals = [ctl.add_goal(t, [study]) for t in ("Run a 5k", "Read more", "Sleep earlier", "Call grandparents")]
    start_remote(ctl, [study])
    local.route = {"dot": False, "goals": True}
    provider.replies = [{"answer": "Pausing it makes sense.", "dot": "", "proposals": [
        blank(kind="goal_status", target=f"G{i}", status="paused") for i in range(1, 5)
        if "Run" in ctl.goal(goals[i - 1])["text"]]}]
    remote_send(ctl, "Please pause my running goal for now.")
    prompt = provider.calls[-1]["prompt"]
    assert "APP REQUEST (from the app)" in prompt and router.GOALS_TASK in prompt
    assert all(name in prompt for name in ("Run a 5k", "Read more", "Sleep earlier", "Call grandparents"))
    [p] = ctl.chat_proposals()
    assert p["kind"] == "goal_status" and p["payload"] == {"goal_id": goals[0], "status": "paused",
                                                         "reason": "You asked for this."}
    assert p["turn_id"] == ctl.turns()[-1]["id"]                        # under the answer
    ctl.accept_proposal(p["id"])
    assert ctl.goal(goals[0])["status"] == "paused"


def test_a_goal_request_the_answer_leaves_out_becomes_a_notice(env):
    ctl, provider, local, _ = env
    start_remote(ctl)
    local.route = {"dot": False, "goals": True}
    remote_send(ctl, "Add a new goal to learn Spanish.")
    [p] = ctl.chat_proposals()
    assert p["kind"] == "notice" and "didn't include the change" in p["payload"]["text"]


def test_a_goal_action_the_user_did_not_ask_for_is_dropped(env):
    ctl, provider, _, _ = env
    study = ctl.create_context("Study", "")
    ctl.add_goal("Run a 5k", [study])
    start_remote(ctl, [study])
    provider.replies = [{"answer": "Okay.", "dot": "Please add a run.", "proposals": [
        blank(kind="goal_delete", target="G1")]}]
    remote_send(ctl, "Running has been hard lately.")
    assert ctl.chat_proposals() == []                                   # no Dot part and no deletion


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
        assert provider.calls[-1]["web_search"] is True               # earlier sessions get web search too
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
    assert "<<DATA earlier conversation" in first and "A local message about Jordan." in first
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
        assert ctl.store.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
        assert ctl.mem.execute("SELECT provider_conversation FROM sessions").fetchone()[0]
    finally:
        ctl.shutdown()


def proposal_reply():
    return {"answer": "That sounds like real progress.", "dot": "", "proposals": [
        {"kind": "context_update", "target": "C2", "change": "append", "text": "Moved in with Jordan.",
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


def label_of(messages, name):
    """The label (C1, ...) the commit request gave a context."""
    import re
    return re.search(r"<<DATA: CONTEXT (C\d+) “" + name + "”>>", messages[1]["content"]).group(1)


def test_proposals_milestones_commit_and_achievements(env):
    ctl, provider, local, _ = env
    study = ctl.create_context("Study", "Second year.")
    home = ctl.create_context("Home", "Lives alone.")
    g1 = ctl.add_goal("Pass the exam", [study, home], milestones=[{"title": "Book the exam"}])
    start_remote(ctl, [study, home])
    provider.replies = [proposal_reply()]
    remote_send(ctl, "I booked the exam! Jordan moved in, and I want to run a 5k.")
    pending = ctl.chat_proposals()
    # The provider's suggestions are cards under its answer. Its context update is dropped: the user didn't
    # ask for one, and contexts are updated by the end-of-session commit.
    assert [p["kind"] for p in pending] == ["milestone_status", "goal_new", "goal_note"]
    reply_turn = ctl.turns()[-1]["id"]
    assert pending[0]["turn_id"] == reply_turn and pending[0]["payload"]["reason"] == "Booked it"
    # milestone confirmed: the shared goal shows the same progress in both contexts
    result = ctl.accept_proposal(pending[0]["id"])
    assert result["goal_ready"] == g1
    for c in (study, home):
        g = goals_repo.goals_for_contexts(ctl.store, [c])[0]
        assert ctl.goal_progress(g["id"])["label"] == "1 of 1 milestone met"
    # adjusted new goal; the note is left unconfirmed
    adjusted = {**pending[1]["payload"], "title": "Run a 5k in spring"}
    new_goal = ctl.accept_proposal(pending[1]["id"], adjusted)["record"]
    assert ctl.goal(new_goal)["text"] == "Run a 5k in spring" and ctl.goal_contexts(new_goal)[0]["id"] == home
    # End session commits the resolution to the context it belongs to, with no approval step
    local.commit = lambda m: {"summary": "You booked the exam and Jordan moved in.", "goals": [],
                              "contexts": [{"context": label_of(m, "Home"), "text": "Jordan moved in with me."}]}
    ctl.end_session()
    settle(ctl)
    assert ctl.context(home)["body"].startswith("Lives alone.\n\n") and \
        ctl.context(home)["body"].endswith(": Jordan moved in with me.")
    assert ctl.context(study)["body"] == "Second year."                   # never copied into other contexts
    assert ctl.progress(g1) == []                                          # the unconfirmed note wasn't saved
    assert ctl.last_commit()["record"]["unconfirmed"] == ["goal_note"]
    assert ctl.chat_proposals(statuses=("pending", "in_review")) == []
    # the commit request went to the local model only
    assert "Jordan" in local.reviews[-1][1]["content"] and all("Jordan moved in with me" not in c["prompt"]
                                                               for c in provider.calls)
    # all milestones met: completing moves it to Achievements and out of the prompt context
    ctl.complete_goal(g1)
    assert [a["id"] for a in ctl.achievements()] == [g1]
    assert g1 not in [g["id"] for g in ctl.goals()]
    ctl.new_session()
    ctl.select_context(study)
    assert g1 not in [g["id"] for g in ctl.goals_in_view()]


def test_commit_builds_on_the_users_own_edit(env):
    ctl, provider, local, _ = env
    home = ctl.create_context("Home", "Lives alone.")
    start_remote(ctl, [home])
    remote_send(ctl, "Jordan moved in.")
    ctl.update_context(home, body="Lives alone with a cat.")               # the user edits it during the chat
    local.commit = {"summary": "s", "goals": [], "contexts": [{"context": "C1", "text": "Jordan moved in."}]}
    ctl.end_session()
    settle(ctl)
    body = ctl.context(home)["body"]
    assert body.startswith("Lives alone with a cat.\n\n") and body.endswith(": Jordan moved in.")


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
    provider.replies = [{"answer": "A 10k it is.", "dot": "", "proposals": [blank(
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


def test_unconfirmed_goal_change_is_not_applied_by_the_commit(env):
    ctl, provider, _, _ = env
    study = ctl.create_context("Study", "")
    g1 = ctl.add_goal("Run a 5k", [study], milestones=[{"title": "Run 2k"}])
    start_remote(ctl, [study])
    provider.replies = [{"answer": "Noted.", "dot": "", "proposals": [blank(kind="goal_update", target="G1",
                                                                outcome="Enjoy running again")]}]
    remote_send(ctl, "I care more about enjoying it now.")
    ctl.end_session()
    settle(ctl)
    assert ctl.goal(g1)["outcome"] == ""
    assert ctl.last_commit()["record"]["unconfirmed"] == ["goal_update"]


def test_continue_after_a_commit_keeps_the_conversation_and_covers_only_new_turns(env):
    ctl, provider, local, _ = env
    home = ctl.create_context("Home", "Lives alone.")
    start_remote(ctl, [home])
    remote_send(ctl, "Jordan moved in last week.")
    sid, cid = ctl.current.id, ctl.remote_state()["conversation"]
    local.commit = {"summary": "First part.", "goals": [], "contexts": [{"context": "C1", "text": "Jordan moved in."}]}
    ctl.end_session()
    settle(ctl)
    assert ctl.context(home)["body"].endswith(": Jordan moved in.")
    assert ctl.session(sid)["state"] == "reviewed"
    # come back later and continue in the same provider conversation
    ctl.new_session()
    ctl.open_session(sid)
    ctl.continue_session(sid)
    assert ctl.session(sid)["state"] == "open" and ctl.current.route == "remote"
    remote_send(ctl, "We set up a chore rota tonight.")
    assert provider.calls[-1]["cid"] == cid and provider.calls[-1]["create"] is False
    assert ctl.remote_state()["conversation"] == cid
    # the second commit reads only what came after the first one
    local.commit = {"summary": "Second part.", "goals": [], "contexts": [{"context": "C1", "text": "We have a rota."}]}
    ctl.end_session()
    settle(ctl)
    sent = local.reviews[-1][1]["content"]
    assert "chore rota" in sent and "moved in last week" not in sent
    assert ctl.session(sid)["summary"] == "First part.\n\nSecond part."
    body = ctl.context(home)["body"]
    assert body.count("Jordan moved in.") == 1 and body.endswith(": We have a rota.")
    with pytest.raises(ValueError):
        ctl.return_to_chat(sid)                    # a finished session is continued, not returned to


def test_continuing_needs_a_finished_session(env):
    ctl, _, _, _ = env
    ctl.write_journal("A synthetic note.")
    with pytest.raises(ValueError):
        ctl.continue_session(ctl.current.id)
