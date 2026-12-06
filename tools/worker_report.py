"""Summarises worker_logs/runs.jsonl as a Markdown table (counts and timings only)."""
import json
import os

LOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "worker_logs", "runs.jsonl")


def main():
    runs = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]
    print("| Task | Model | Result | Attempts | Wall time (s) | Prompt tokens | Output tokens |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    tot = {"attempts": 0, "seconds": 0.0, "prompt_tokens": 0, "output_tokens": 0}
    for r in runs:
        print(f"| {r['label']} | {r['model']} | {r['status']} | {r['attempts']} | {r['seconds']} | "
              f"{r['prompt_tokens']} | {r['output_tokens']} |")
        for k in tot:
            tot[k] += r[k]
    passed = sum(r["status"] == "passed" for r in runs)
    print(f"| **Total ({len(runs)} runs, {passed} passed)** | | | {tot['attempts']} | {round(tot['seconds'], 1)} | "
          f"{tot['prompt_tokens']} | {tot['output_tokens']} |")


if __name__ == "__main__":
    main()
