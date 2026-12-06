"""Measures how reliably chat requests ("I booked the exam", "change that goal to a 10k") are recognised.

Runs synthetic messages against the real local model through app/intent.py and compares the settled
requests (intent and target, or "choose" when the user would be asked) with the expected ones. Prints
per-case results, accuracy and timings. Synthetic goals and text only; nothing is stored or sent anywhere
except the local Ollama server.

    .venv\\Scripts\\python tools\\eval_requests.py [--model qwen3.5:9b] [--rules-only]
"""
import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import intent  # noqa: E402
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

# message -> expected settled requests, as {(intent, label)}; label "" for a new goal, "?" for "ask the user"
CASES = [
    ("I booked the exam this morning!", {("milestone_met", "M1")}),
    ("Done with booking the exam, got the confirmation email", {("milestone_met", "M1")}),
    ("I bought running shoes yesterday", {("milestone_met", "M3")}),
    ("Finally did the mock test, scored 70%", {("milestone_met", "M2")}),
    ("Actually the mock test isn't done, I only did half of it", {("milestone_reopen", "M2")}),
    ("Can you change my running goal to a 10k?", {("goal_change", "G2")}),
    ("Change the exam goal's outcome to passing with a B", {("goal_change", "G1")}),
    ("Delete the reading goal, I'm not into it anymore", {("goal_delete", "G3")}),
    ("Let's get rid of the 5k goal", {("goal_delete", "G2")}),
    ("Let's pause the running goal until my knee heals", {("goal_pause", "G2")}),
    ("Please put the novels goal on hold", {("goal_pause", "G3")}),
    ("I want to start reading novels again, resume that goal", {("goal_resume", "G3")}),
    ("I'm going to give up on the reading goal", {("goal_close", "G3")}),
    ("Mark the statistics exam goal as complete", {("goal_complete", "G1")}),
    ("Add a milestone to the exam goal: review chapter 4", {("milestone_add", "G1")}),
    ("Remove the shoes milestone, I already have some", {("milestone_remove", "M3")}),
    ("Rename the booking milestone to 'Book the June exam'", {("milestone_edit", "M1")}),
    ("Add a new goal: learn to swim this summer", {("goal_add", "")}),
    ("I want a new goal to call my grandma every week", {("goal_add", "")}),
    ("Note on my running goal: ran 3 km without stopping", {("goal_note", "G2")}),
    ("Add to my study context that the exam moved to June", {("context_add", "C1")}),
    ("I want to pause a goal", {("goal_pause", "?")}),
    ("I finished one of the milestones today", {("milestone_met", "?")}),
    # not requests
    ("I feel tired today and a bit low", set()),
    ("My goal this week is just to rest", set()),
    ("The exam is stressing me out", set()),
    ("I ran a bit today but it was hard", set()),
    ("What should my next milestone be?", set()),
    ("Let's pause here for today", set()),
    ("Running makes me feel better", set()),
    ("I talked to my sister about my goals", set()),
    ("Reading always calms me down before bed", set()),
]


# Held out: written after the rules were tuned on CASES and never used to change them. Report these separately.
HELD_OUT = [
    ("Got my confirmation email for the exam booking", {("milestone_met", "M1")}),
    ("shoes are bought!", {("milestone_met", "M3")}),
    ("could you make the 5k goal a half marathon instead", {("goal_change", "G2")}),
    ("scrap the novels goal", {("goal_delete", "G3")}),
    ("I need a break from running, freeze that goal for now", {("goal_pause", "G2")}),
    ("let's bring the reading goal back", {("goal_resume", "G3")}),
    ("the statistics exam goal is done, I passed!", {("goal_complete", "G1")}),
    ("add 'take a practice exam' as a milestone for the stats goal", {("milestone_add", "G1")}),
    ("drop the mock test milestone", {("milestone_remove", "M2")}),
    ("I'd like to set a new goal of drinking more water", {("goal_add", "")}),
    ("for the running goal, note that my knee hurt after 2 km", {("goal_note", "G2")}),
    ("put in my study context that I switched to evening classes", {("context_add", "C1")}),
    ("oops, I haven't actually bought the shoes yet", {("milestone_reopen", "M3")}),
    ("I'm proud of how my week went", set()),
    ("goals feel overwhelming right now", set()),
    ("I went for a run with a friend", set()),
    ("my sister booked a trip to Spain", set()),
    ("what milestones do I have left?", set()),
    ("I'm reading a great book", set()),
    ("I keep thinking about the exam results", set()),
]


def settled(plan_requests_out, message, catalog):
    out = set()
    for r in plan_requests_out:
        label, options = intent.resolve(r, message, catalog)
        out.add((r.intent, "?" if label is None else label))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3.5:9b")
    ap.add_argument("--rules-only", action="store_true", help="skip the model (as when it is unavailable)")
    ap.add_argument("--set", choices=("tuning", "held-out"), default="tuning")
    args = ap.parse_args()
    cases = CASES if args.set == "tuning" else HELD_OUT
    catalog = intent.build_catalog(GOALS, CONTEXTS)
    client = OllamaClient(DEFAULT_URL)
    ok = gated_out = false_pos = 0
    times = []
    for message, expected in cases:
        if not intent.gate(message, catalog):
            got, note = set(), "gate: no model call"
            gated_out += 1
        else:
            start = time.time()
            if args.rules_only:
                reqs, note = intent.rule_requests(message, catalog), "rules"
            else:
                try:
                    reqs = intent.classify(client, args.model, message, catalog, [], CancelToken())
                    reqs, note = intent.Pipeline._agree_with_rules(reqs, message, catalog), "model+rules"
                except Exception as e:        # noqa: BLE001 - the app falls back to rules the same way
                    reqs, note = intent.rule_requests(message, catalog), f"rules ({type(e).__name__})"
                times.append(time.time() - start)
            got = settled(reqs, message, catalog)
        hit = got == expected
        ok += hit
        false_pos += bool(got) and not expected
        print(f"{'OK ' if hit else 'BAD'} {message[:58]:58} want={sorted(expected)} got={sorted(got)} [{note}]")
    n = len(cases)
    print(f"\n{ok}/{n} exact ({100 * ok / n:.0f}%). False positives on non-requests: {false_pos}/"
          f"{sum(1 for _, e in cases if not e)}. Gate skipped the model for {gated_out} message(s).")
    if times:
        times.sort()
        print(f"Model time per gated message: median {times[len(times) // 2]:.1f} s, max {times[-1]:.1f} s.")


if __name__ == "__main__":
    main()
