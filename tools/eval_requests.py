"""Measures how reliably the router (app/router.py) sees what a message needs besides an answer.

Runs synthetic messages against the real local model and compares the route ("dot": something for Dot, the
scheduling assistant in Slack; "goals": a change to goals, milestones, notes or contexts) with the expected
one. With --answer, routed messages are also answered by the local model in the router's format, and the
answer and the message for Dot are printed, as the app would split them. Prints per-case results, accuracy and
timings. Synthetic goals and text only; nothing is stored or sent anywhere except the local Ollama server.

    .venv\\Scripts\\python tools\\eval_requests.py [--model qwen3.5:9b] [--set tuning|held-out|dot] [--rules-only]
        [--answer]
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import matching, prompts, router  # noqa: E402
from app.domain import Feeling, SessionSettings  # noqa: E402
from app.ollama_client import DEFAULT_URL, CancelToken, OllamaClient  # noqa: E402

GOALS = [
    {"goal": {"id": "g-exam", "text": "Pass the statistics exam", "status": "active"},
     "milestones": [{"id": "m-book", "title": "Book the exam", "criteria": "Confirmation email", "status": "open"},
                    {"id": "m-mock", "title": "Do a mock test", "criteria": "", "status": "met"}]},
    {"goal": {"id": "g-run", "text": "Run a 5k", "status": "active"},
     "milestones": [{"id": "m-shoes", "title": "Buy running shoes", "criteria": "", "status": "open"}]},
    {"goal": {"id": "g-read", "text": "Read more novels", "status": "paused"}, "milestones": []},
]
CONTEXTS = [{"id": "c-study", "name": "Study", "version": 1}]
G, D, B, N = "goals", "dot", "both", ""          # expected route

CASES = [
    ("I booked the exam this morning!", G),
    ("Done with booking the exam, got the confirmation email", G),
    ("I bought running shoes yesterday", G),
    ("Finally did the mock test, scored 70%", G),
    ("Actually the mock test isn't done, I only did half of it", G),
    ("Can you change my running goal to a 10k?", G),
    ("Change the exam goal's outcome to passing with a B", G),
    ("Delete the reading goal, I'm not into it anymore", G),
    ("Let's get rid of the 5k goal", G),
    ("Let's pause the running goal until my knee heals", G),
    ("Please put the novels goal on hold", G),
    ("I want to start reading novels again, resume that goal", G),
    ("I'm going to give up on the reading goal", G),
    ("Mark the statistics exam goal as complete", G),
    ("Add a milestone to the exam goal: review chapter 4", G),
    ("Remove the shoes milestone, I already have some", G),
    ("Rename the booking milestone to 'Book the June exam'", G),
    ("Add a new goal: learn to swim this summer", G),
    ("I want a new goal to call my grandma every week", G),
    ("Note on my running goal: ran 3 km without stopping", G),
    ("Add to my study context that the exam moved to June", G),
    ("I want to pause a goal", G),
    ("I finished one of the milestones today", G),
    # nothing besides an answer
    ("I feel tired today and a bit low", N),
    ("My goal this week is just to rest", N),
    ("The exam is stressing me out", N),
    ("I ran a bit today but it was hard", N),
    ("What should my next milestone be?", N),
    ("Let's pause here for today", N),
    ("Running makes me feel better", N),
    ("I talked to my sister about my goals", N),
    ("Reading always calms me down before bed", N),
]

# Held out: never used to change the router prompt. Report these separately.
HELD_OUT = [
    ("Got my confirmation email for the exam booking", G),
    ("shoes are bought!", G),
    ("could you make the 5k goal a half marathon instead", G),
    ("scrap the novels goal", G),
    ("I need a break from running, freeze that goal for now", G),
    ("let's bring the reading goal back", G),
    ("the statistics exam goal is done, I passed!", G),
    ("add 'take a practice exam' as a milestone for the stats goal", G),
    ("drop the mock test milestone", G),
    ("I'd like to set a new goal of drinking more water", G),
    ("for the running goal, note that my knee hurt after 2 km", G),
    ("put in my study context that I switched to evening classes", G),
    ("oops, I haven't actually bought the shoes yet", G),
    ("I'm proud of how my week went", N),
    ("goals feel overwhelming right now", N),
    ("I went for a run with a friend", N),
    ("my sister booked a trip to Spain", N),
    ("what milestones do I have left?", N),
    ("I'm reading a great book", N),
    ("I keep thinking about the exam results", N),
]

# Requests for Dot, often mixed with feelings, and talk about schedules that asks for nothing.
DOT_CASES = [
    ("Send this to Dot: Hello Dot", D),
    ("I'm exhausted after this week. Put a rest day on my calendar for Friday.", D),
    ("I feel anxious about the exam, can you add a 2 hour study block on Sunday morning to my schedule?", D),
    ("ugh, today was rough. remind me to call the dentist tomorrow at 9", D),
    ("tell Dot I can't make the gym on Wednesday", D),
    ("I want to go running three times a week, could you schedule that for me?", D),
    ("I booked the exam! Also please block Thursday afternoon for revision.", B),
    ("I'm feeling better today and I'd like you to add this to my schedule: lunch with a friend Saturday 1pm", D),
    ("My schedule feels way too full this month", N),
    ("I keep forgetting things on my calendar and it stresses me out", N),
    ("I talked to Dot yesterday about my week", N),
    ("I had a dentist appointment today and it went fine", N),
    ("that song reminds me of home", N),
    ("remind me why I wanted this in the first place", N),
]


def expected_route(kind):
    return router.Route(dot=kind in (D, B), goals=kind in (G, B))


def answer(client, model, message, r, catalog):
    """The local model's routed answer, as the app asks for it (app/controller.py)."""
    settings = SessionSettings(feeling=Feeling.READY)
    messages = prompts.chat_messages(settings, [{"role": "user", "text": message}])
    task = router.task_text(r, with_guide=True)
    if r.goals:
        task += "\n\nLABELS FOR CHANGES (the user's goals, milestones and contexts)\n" + catalog.text()
    messages.append({"role": "system", "content": task + "\n\n" + router.FORMAT})
    raw, _ = client.chat(model, messages, 900, CancelToken(), json_schema=router.OUTPUT_SCHEMA)
    return router.split(router.parse_json(raw), r, catalog.labels)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3.5:9b")
    ap.add_argument("--rules-only", action="store_true", help="skip the model (as when it is unavailable)")
    ap.add_argument("--set", choices=("tuning", "held-out", "dot"), default="tuning")
    ap.add_argument("--answer", action="store_true", help="also answer routed messages in the router's format")
    args = ap.parse_args()
    cases = {"tuning": CASES, "held-out": HELD_OUT, "dot": DOT_CASES}[args.set]
    catalog = matching.build_catalog(GOALS, CONTEXTS)
    client = OllamaClient(DEFAULT_URL)
    ok = gated_out = false_pos = 0
    times = []
    for message, kind in cases:
        want = expected_route(kind)
        names = catalog.names_in(message)
        start = time.time()
        if not router.gate(message, names):
            got, gated_out = router.Route(), gated_out + 1
        elif args.rules_only:
            got = router.rules(message, names)
        else:
            got = router.route(client, args.model, message, catalog, [], CancelToken())
            times.append(time.time() - start)
        hit = (got.dot, got.goals) == (want.dot, want.goals)
        ok += hit
        false_pos += got.any() and not want.any()
        print(f"{'OK ' if hit else 'BAD'} {message[:60]:60} want dot={want.dot:d} goals={want.goals:d}  "
              f"got dot={got.dot:d} goals={got.goals:d} [{got.source}]")
        if args.answer and got.any():
            try:
                out = answer(client, args.model, message, got, catalog)
                print(f"      answer: {out.answer[:150]}")
                if out.dot:
                    print(f"      to Dot: {out.dot}")
                for p in out.proposals:
                    print(f"      card:   {p['kind']} {p['payload']}")
                for m in out.missing:
                    print(f"      notice: {m['payload']['title']}")
            except Exception as e:        # noqa: BLE001 - reported, as the app would show a failed reply
                print(f"      answer failed: {type(e).__name__}: {e}")
    n = len(cases)
    print(f"\n{ok}/{n} routed as expected ({100 * ok / n:.0f}%). False positives on plain talk: {false_pos}/"
          f"{sum(1 for _, k in cases if not k)}. The gate skipped the model for {gated_out} message(s).")
    if times:
        times.sort()
        print(f"Routing time per gated message: median {times[len(times) // 2]:.1f} s, max {times[-1]:.1f} s.")


if __name__ == "__main__":
    main()
