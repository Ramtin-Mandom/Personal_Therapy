"""Runs the local-worker skill unchanged and records per-call metrics.

Usage is identical to local_worker.py, plus an optional --label NAME first:
    py tools/run_worker.py --label titles --project . --task-file ... --tests ... --out ...

Each Ollama call's token counts and timings are appended to worker_logs/runs.jsonl,
followed by one summary line for the whole run (status, attempts, seconds). Only
counts and timings are logged, never prompts or code.
"""
import importlib.util
import json
import os
import sys
import time

SKILL = os.path.join(os.path.expanduser("~"), ".claude", "skills", "local-worker", "local_worker.py")
LOG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "worker_logs", "runs.jsonl")


def main():
    args = sys.argv[1:]
    label = "unnamed"
    if args[:1] == ["--label"]:
        label, args = args[1], args[2:]
    model = args[args.index("--model") + 1] if "--model" in args else "qwen3.5:9b"
    spec = importlib.util.spec_from_file_location("local_worker", SKILL)
    lw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lw)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    original = lw.ollama
    calls = []

    def recording(path, body=None, timeout=600):
        t0 = time.time()
        r = original(path, body, timeout)
        if path == "/api/chat":
            calls.append({"prompt_tokens": r.get("prompt_eval_count", 0),
                          "output_tokens": r.get("eval_count", 0),
                          "model_seconds": round(time.time() - t0, 1)})
        return r

    lw.ollama = recording
    sys.argv = [SKILL] + args
    t0 = time.time()
    code = 0
    try:
        lw.main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
    finally:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "label": label, "model": model, "exit": code,
                "status": {0: "passed", 1: "failed"}.get(code, "setup_error"),
                "attempts": len(calls), "seconds": round(time.time() - t0, 1),
                "prompt_tokens": sum(c["prompt_tokens"] for c in calls),
                "output_tokens": sum(c["output_tokens"] for c in calls),
                "calls": calls, "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }) + "\n")
    sys.exit(code)


if __name__ == "__main__":
    main()
