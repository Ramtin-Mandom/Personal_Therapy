# Claude Code instructions

@AGENTS.md

## Local worker

When I say **use worker**, invoke the installed `local-worker` skill for suitable parts of the task, using the local Ollama model `qwen3.5:9b` to save Claude credits. Follow the skill's `SKILL.md` for exit codes, review and escalation. Claude owns the task, tests, review and final result.

**Delegate** one small, testable job at a time, such as a function, a class, boilerplate, parsing, format conversion or a well-understood fix.

**Keep for Claude:** architecture, hard algorithms, changes across many files, work without a reliable test, and anything that protects privacy, consent or safety in this app. That includes prompt minimization and substitution, remote-send previews and consent, immediate-danger and medical-request handling, memory approval and review transactions, deletion and restore, adapter isolation, credentials, and Schedule Maxing auth and writes.

1. Write focused unit tests first in `tests/test_*.py`, in the project's normal pytest style. The worker never sees the tests or their expected answers.
2. Write the specification in `worker_tasks/<name>.md` using the spec template in `SKILL.md`: exact signature, an input → result table with edge and error cases, exact SQL with named parameters for storage code, and the forbidden literals. Give the worker only the relevant source lines. Keep real sessions, transcripts, memory and credentials out of its inputs. Use synthetic examples only.
3. Run the worker in project mode from the repository root, so the code and tests can import the app's packages and use the project's `.venv` and pytest. It escalates to `gemma4:12b` on its own and logs counts and timings (never prompts or code) to `worker_logs/runs.jsonl`. From PowerShell:

   ```powershell
   py "$env:USERPROFILE\.claude\skills\local-worker\local_worker.py" --project . --task-file worker_tasks/x.md --context app/text.py --tests tests/test_x.py --out app/x.py --escalate gemma4:12b --log worker_logs/runs.jsonl --label x
   ```

   Pass as `--context` the file being edited and the project modules the new code imports. For a large module, pass only the lines needed: `--context app/db.py:40-75` or `--context-grep "CREATE TABLE goals" app/db.py`. Use the same path for `--out` when editing an existing file. Use the task name as `--label`. Summarize the log with `.venv\Scripts\python tools\worker_report.py`.

4. Read the full change even when the worker passes, starting with the report's `REVIEW FLAGS`, fix what is needed, and rerun the focused unit tests. Never weaken a test. If both models fail, fix it directly or implement it yourself, and rewrite the spec first when the report says `LIKELY SPEC PROBLEM`. Keep worker execution on local Ollama with no hosted fallback. If the skill or Ollama is unavailable, finish directly and report the blocker.
5. Report what was delegated, whether the worker passed, what Claude changed or verified, and where the result was saved. The testing rules in `AGENTS.md` still apply at every stage.
