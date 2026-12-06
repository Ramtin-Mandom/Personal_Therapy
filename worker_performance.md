# Local worker performance: building version 0.1.0

This note covers what happened when routine coding for the first version was delegated to local Ollama models through the `local-worker` skill. Claude supervised: it wrote the tests and specifications, reviewed every result, and fixed or escalated failures. All numbers come from `worker_logs/runs.jsonl`, which `tools/run_worker.py` records around the unchanged skill. Regenerate the table with `.venv\Scripts\python tools\worker_report.py`.

## Summary

- **What was delegated:** 12 self-contained modules (1,274 lines, about 26% of the app's 4,971 lines): settings types, date labels, context selection, stream parsing, reply cleaning, review parsing, layout rules, the colour palette, export formatting, and the session, goal and export storage functions.
- **What Claude kept:** the parts CLAUDE.md reserves, plus the UI. That covers the database schema, safety checks, prompt templates, the review-commit transaction, deletion, backup and restore, the loopback-only model adapter, the background worker, the controller and every Tk screen.
- **Outcome:** all 12 delegated modules are in the app and pass their tests. Four were accepted unchanged. Four needed only cosmetic cleanup. Four needed real bug fixes from Claude, and two of those had passed every test.
- **Pass rate:** 9 of 17 worker runs passed (53%). Without any spec or model escalation, 7 of 12 modules passed (58%). Only 6 passed on the first attempt.
- **Time:** 25 minutes of GPU time over 36 model calls. Most of it overlapped with Claude writing the UI and controller, so the real delay was small.
- **Claude tokens saved:** modest. Roughly 3,800 output tokens (about 37% of the delegated code, under 5% of the whole task), paid for with more input tokens spent reading and reviewing. See [Token accounting](#token-accounting).

## Every run

| Task | Model | Result | Attempts | Wall time (s) | Prompt tokens | Output tokens |
| --- | --- | --- | --- | --- | --- | --- |
| domain | qwen3.5:9b | passed | 3 | 43.4 | 2032 | 1634 |
| timefmt | qwen3.5:9b | failed | 3 | 42.3 | 3259 | 1611 |
| context | qwen3.5:9b | passed | 1 | 25.9 | 737 | 1061 |
| ollama_stream | qwen3.5:9b | passed | 1 | 19.8 | 620 | 757 |
| reply_text | qwen3.5:9b | failed | 3 | 48.5 | 2030 | 1998 |
| reply_text_gemma | gemma4:12b | passed | 2 | 167.8 | 1617 | 1688 |
| review_parse | qwen3.5:9b | failed | 3 | 99.3 | 2592 | 4329 |
| layout | qwen3.5:9b | passed | 1 | 18.7 | 431 | 703 |
| palette | qwen3.5:9b | passed | 1 | 23.8 | 657 | 965 |
| export_format | qwen3.5:9b | passed | 1 | 23.9 | 852 | 956 |
| sessions_repo | qwen3.5:9b | failed | 3 | 115.6 | 7179 | 3792 |
| goals_repo | qwen3.5:9b | failed | 3 | 313.7 | 5900 | 11639 |
| sessions_repo_gemma | gemma4:12b | passed | 1 | 78.3 | 1087 | 1382 |
| goals_repo_gemma | gemma4:12b | failed | 3 | 196.5 | 4393 | 3947 |
| review_parse_v2 | qwen3.5:9b | failed | 3 | 87.4 | 4194 | 4602 |
| export_data | qwen3.5:9b | passed | 1 | 23.8 | 1656 | 656 |
| review_parse_gemma | gemma4:12b | failed | 3 | 196.3 | 4634 | 3885 |
| **Total (17 runs, 9 passed)** | | | 36 | 1525.0 | 43870 | 45605 |

By model: qwen3.5:9b made 13 runs, passed 7, used 27 attempts and 886 s, and produced 34,703 output tokens. gemma4:12b made 4 runs, passed 2, used 9 attempts and 639 s, and produced 10,902 output tokens. Hardware: RTX 3060 Ti 8 GB, Ryzen 5 5600X, 32 GB RAM.

## What happened to each module

| Module | How it got in | What Claude changed in review |
| --- | --- | --- |
| `app/context.py` | qwen, first attempt | Nothing. |
| `app/ollama_stream.py` | qwen, first attempt | Nothing. One convoluted `eval_count` check is harmless and was left. |
| `app/ui/layout.py` | qwen, first attempt | Nothing. |
| `app/reply_text.py` | qwen failed 3/3 (syntax). gemma passed on attempt 2 | Nothing. |
| `app/domain.py` | qwen, attempt 3 | Moved a stray mid-file `import dataclasses` to the top. Removed an unused import. |
| `app/export_format.py` | qwen, first attempt | Removed an unused import. |
| `app/export_data.py` | qwen, first attempt | Removed an unused import. |
| `app/sessions_repo.py` | qwen failed (9/14). gemma passed first try with a smaller spec | Removed an unused import. |
| `app/timefmt.py` | qwen failed 3/3 with the same bug (18/23 tests) | Fixed a sign error in `day_label` (`delta == -1` should be `1`), 2 lines. |
| `app/goals_repo.py` | qwen failed (4/10). gemma failed 3/3 with the same bug (8/10) | `update_goal` bound `goal_id` before `updated_utc`, so the `WHERE` matched nothing. Reordered 3 lines. |
| `app/review_parse.py` | qwen failed twice, gemma once, all on an optional code fence (3/13) | Made the fence optional (about 8 lines). Replaced a silent `except: return []` that would have erased a stored review draft without warning. |
| `app/ui/palette.py` | qwen, first attempt, **all tests passing** | Fixed two hidden bugs. The registry path was doubled (`HKEY_CURRENT_USER\HKEY_CURRENT_USER\…`), so "Follow system" always fell back to light. `QueryValueEx` was unpacked into 3 values instead of 2, which only showed once the path was fixed. |

## Flaws

1. **The code extractor breaks on triple backticks inside code.** `review_parse` needed a regex for markdown code fences. The worker's reply then contained three backticks inside its own fenced block, and `local_worker.py`'s `extract_code` cut the file there. The result was a syntax error on every attempt. Rewording the spec to build the fence as `` "`" * 3 `` fixed the syntax.
2. **qwen will not write `<think>` tags in code.** `reply_text` had to strip `<think>…</think>` blocks, and all three qwen attempts produced code that did not compile. Our first explanation was that Ollama's thinking parser removed the tags, but a probe on 5 December showed the model itself is the cause. qwen3.5 treats these tags as its own control tokens. Asked for the regex alone, it refused, calling the pattern a prompt-injection risk. Asked for the function, it rewrote the tag as `<thinking>` and looped in its docstring for about 34 KB. Ollama's raw endpoint, which skips the parser, gave the same output. gemma does not use these tags and passed. The same probe found a workaround: when the spec says to build the tag as `'th' + 'ink'`, qwen writes correct code on the first try.
3. **A large `--context` file makes the worker slow and worse.** Passing all of `db.py` raised the context to 8,192 tokens and spilled qwen onto the CPU. Attempts took 70–167 s instead of about 20 s, and quality dropped (syntax errors, 4/10 tests). Putting only the two relevant `CREATE TABLE` statements into the spec brought gemma back to a first-try pass on `sessions_repo`.
4. **Retries repeat the same bug.** In 6 of the 8 failed runs, every attempt hit the same defect: the `timefmt` sign, the `reply_text` and `review_parse` transport problems, the `goals_repo` parameter order (gemma), and the `review_parse` fence (with both models). Retries rescued only two runs: `domain` (qwen, attempt 3) and `reply_text` (gemma, attempt 2). This matches the skill's own note that a first-attempt failure should be escalated rather than retried.
5. **Passing tests do not mean correct code.** `palette.py` passed 9/9 tests while "Follow system" was broken, because tests cannot read the real Windows registry. Only reviewing the code found it. Every worker file needed a full read.
6. **The spec is the bottleneck.** In `review_parse` both models made the identical mistake on one ambiguous sentence ("then json.loads the stripped result"). When two different models misread a spec the same way, the spec is at fault.
7. **Sloppy style.** The workers left mid-file imports, unused imports, and a silent `except` that hid data loss. None of this fails a test, but each needed cleanup.

## Benefits

- **Simple pure functions worked well.** Context ranking, stream parsing, layout rules, export formatting and the export collector each passed on the first attempt in about 20 s and were accepted almost unchanged.
- **Escalating to gemma4:12b helped.** It passed 2 of the 4 tasks qwen failed (`reply_text`, `sessions_repo`), at roughly 3–4 times the time per attempt.
- **It ran in parallel.** While the GPU worked, Claude wrote the schema, safety and prompt modules, the controller, the review transaction and all the Tk screens. The 25 GPU minutes cost little real time.
- **It was free and private.** Code and specs never left the machine. The specs and tests used only synthetic examples, and no real sessions or credentials were involved.
- **It forced tests first.** The 12 test files written for the worker stay in the suite, which has 209 tests. They caught real worker bugs and will keep guarding these modules.

## Token accounting

These are estimates at about 4 characters per token.

| Item | Size | Claude tokens |
| --- | --- | --- |
| Delegated code accepted into the app | 40.9 KB | about 10,200 output tokens Claude did not write |
| Specs Claude wrote for the worker | 23.2 KB | about 5,800 output tokens (extra) |
| Fixes Claude applied to worker code | about 25 lines | about 600 output tokens (extra) |
| Reading worker code and failure logs during review | about 60 KB | about 15,000 input tokens (extra) |
| Tests for delegated modules | 35.5 KB | about 8,900 output tokens. Required by AGENTS.md either way, though written more thoroughly than usual because the worker is a black box. |

**Net effect:** about 10,200 − 5,800 − 600 ≈ **3,800 Claude output tokens saved**, offset by about **15,000 more input tokens**. Input tokens are cheaper than output tokens, so this is roughly break-even to a small saving on the delegated slice, and under 5% of the whole build, where Claude wrote about 3,700 lines of app code. The worker's own 45,605 output tokens cost nothing beyond local electricity.

## How to fix the worker

The worker has three parts, and each needs its own fixes:

- **The skill script:** `%USERPROFILE%\.claude\skills\local-worker\local_worker.py`. It calls the model, extracts the code, runs the checks and retries.
- **The skill's instructions:** `SKILL.md` in the same folder, together with the "Local worker" section of this repo's `CLAUDE.md`. They decide what gets delegated and when to escalate.
- **How Claude writes the specs and tests:** no file holds this. It is the practice, and it depends on Claude following the instructions.

The skill lives outside this repository and other projects use it too. Every new behaviour below should therefore be behind a flag or keep the current default, so older commands still work.

The fixes are listed in priority order. Estimated time saved is per this build, which used 1,525 s of GPU time. Fixes 1–4 together would have skipped or shortened roughly 800 s of it, about half. That figure is a rough estimate from the run log, not a measurement.

| # | Fix | Where | What it would have saved in this build | Effort |
| --- | --- | --- | --- | --- |
| 1 | Extract the outermost code block, not the longest one | script | The first `review_parse` run (3 attempts, 97 s). It also hid the real fence bug until a second run. | Small |
| 2 | Handle model control tokens and refusals | script and specs | The `reply_text` qwen run (3 attempts, 46 s) and the escalation to gemma (165 s) | Small |
| 3 | Cap the context and the output length | script | `goals_repo` on qwen took 70–167 s per attempt instead of about 20 s | Small |
| 4 | Stop retrying a repeated failure and escalate automatically | script and `SKILL.md` | Up to 632 s of failed retries | Medium |
| 5 | Report harness errors separately from model errors | script | Claude's time spent diagnosing fixes 1 and 2 | Small |
| 6 | Add review flags from a static check | script | Cleanup of 5 of the 12 modules; it would have pointed to the `palette.py` registry call | Medium |
| 7 | Keep the worker's file out of the live project tree | script | Nothing observed. It removes a real risk. | Medium |
| 8 | Log metrics from inside the script | script | Removes the need for `tools/run_worker.py` | Small |
| 9 | Use a spec template with examples, exact SQL and forbidden literals | specs and `CLAUDE.md` | The `review_parse` misreading and the `goals_repo` parameter order | Small |
| 10 | Correct `SKILL.md` to match what was measured | `SKILL.md` | Wrong expectations about speed and context | Small |

### 1. Extract the outermost code block

**The problem.** `extract_code` uses the regex ```` ```[\w+#.-]*[ \t]*\n(.*?)``` ```` and keeps the longest match. The `*?` stops at the *first* three backticks it meets. If the code itself contains three backticks, as a regex for markdown fences does, the file is cut at that point. Every attempt then fails with a syntax error, and the model is blamed for it. This was reproduced against the installed skill: a correct six-line reply came out as `import re\nFENCE = re.compile(r"^` and did not compile.

**The change.**

- Work line by line. Take the first line that is only a fence with an optional language tag, and the *last* line that is only a closing fence. Return everything between them.
- A fence inside a string literal is never alone on its line, so it is no longer mistaken for the end of the block. A sketch of this was tested on the failing case and compiles:

  ```python
  def extract_code(text):
      lines = text.splitlines(keepends=True)
      opens = [i for i, l in enumerate(lines) if re.fullmatch(r"\s*`{3,}[\w+#.-]*\s*", l)]
      closes = [i for i, l in enumerate(lines) if re.fullmatch(r"\s*`{3,}\s*", l)]
      if opens and closes and closes[-1] > opens[0]:
          return "".join(lines[opens[0] + 1:closes[-1]])
      return text.strip() + "\n"
  ```

- Keep a fallback: if the result does not compile but the old method's result does, use the old one, and log which method was used.
- A sturdier option is to ask the model to wrap the file in markers that cannot appear in code, such as `<<<FILE` and `FILE>>>`, and to parse those first.

**How to check it.** Add unit tests for `extract_code`, using synthetic replies only:

- a fence inside a string;
- two separate code blocks;
- no fence at all;
- Windows line endings;
- text before and after the block;
- a refusal written as plain prose.

### 2. Handle model control tokens and refusals

**The problem.** qwen3.5 will not write `<think>` or `</think>` as text, because to the model they are control tokens. The probe gave three results:

- Asked for the regex alone, it refused and called the pattern a prompt-injection risk.
- Asked for the function, it wrote `<thinking>` instead and looped in its docstring.
- Ollama's raw endpoint gave the same result, so this is not Ollama's doing.

The skill then turned either reply into a "SYNTAX ERROR", which hid the real cause. The retry hint asked the model to fix a syntax error it could not fix.

**The change.**

- **In the specs:**
  - Never ask for these tags as a single literal. Have the code build them in pieces, for example `TAG = 'th' + 'ink'`, then `re.compile('<' + TAG + '>.*?</' + TAG + '>', re.S)`. With that wording, qwen passed on the first try in the probe.
  - Treat the triple-backtick fence the same way and build it as `` "`" * 3 ``, as we did for `review_parse`.
  - Write each workaround into the spec itself. Do not rely on the model choosing to do it.
- **In the script:**
  - Before calling the model, scan the task text for known control tokens: `<think>`, `</think>`, `<|im_start|>` and `<|im_end|>`.
  - If it finds one and the model is a qwen3 model, warn the supervisor, or switch to gemma straight away (behind a flag such as `--avoid-control-tokens`).
  - After the call, recognise a reply with no code block that starts like a refusal ("I cannot", "I can't", "I'm unable"). Report it as `MODEL REFUSED` instead of a syntax error, and do not retry the same prompt.

### 3. Cap the context and the output length

**The problem with context.** The script raises `num_ctx` on its own whenever the `--context` files are large. It allows about 3 characters per token, plus 2,048 for the reply, up to 32,768. Passing all of `db.py` therefore moved the run to an 8,192-token context. On the 8 GB GPU that pushed part of qwen onto the CPU, and attempts took 70–167 s instead of about 20 s. Quality dropped too. `SKILL.md` says to "keep `--ctx` at its default", but that default is exactly what grew.

**The problem with output.** The script sets no output limit. A model stuck in a loop keeps writing until it stops by itself. In the probe, qwen wrote about 34 KB of repeated docstring. In the build, `goals_repo` averaged about 3,900 output tokens per attempt for a module of about 130 lines.

**The change.**

- **Context:**
  - Make 4,096 a hard ceiling unless `--allow-large-ctx` is passed. If the prompt does not fit, exit with code 2 and say which `--context` file is too large.
  - Add a way to pass part of a file: `--context app/db.py:40-75` for a line range, or `--context-grep "CREATE TABLE goals" app/db.py` for the matching statement. That way the worker sees only the schema lines it needs.
- **Output:**
  - Set `num_predict` to about three times the expected file size. It could be derived from the `--out` file when it exists, with a default of 3,000 tokens.
  - When Ollama reports `done_reason: "length"`, record the attempt as `OUTPUT CUT OFF (model looped or file too long)`, not as a syntax error.

### 4. Stop retrying a repeated failure and escalate automatically

**The problem.** The script always retries the same model twice, at temperature 0.3. In 6 of the 8 failed runs, every attempt hit the same defect. Retries rescued only 2 of the 10 runs that failed their first attempt, and attempts 2–3 of the failed runs used 632 s. `SKILL.md` already says to escalate rather than retry, but the default `--retries 2` works against that.

**The change.**

- Give each failed attempt a signature: the kind of failure (syntax, refusal, cut-off output, tests), the sorted names of the failing tests, and a hash of the code.
- If an attempt's signature matches the previous one, stop retrying that model.
- Add `--escalate gemma4:12b`. After the first failure, or after a repeated signature, the remaining attempts use the stronger model, with the same failure notes in the prompt. On an 8 GB GPU the switch unloads qwen, so the loading time (`load_duration`) belongs in the log (see fix 8).
- If both models fail on the same test with the same signature, stop and report `LIKELY SPEC PROBLEM` (see fix 9). This happened with `review_parse`, where both models read one sentence the same wrong way.
- Change the default to `--retries 1`, and set `--escalate gemma4:12b` in the `CLAUDE.md` command line, so that following the instructions is also the default behaviour.

### 5. Report harness errors separately from model errors

**The problem.** A cut-off extraction, a refusal and a real syntax error all appear as "SYNTAX ERROR". The raw reply is thrown away, so the supervisor cannot tell what the model actually wrote. Finding the causes of fixes 1 and 2 meant reproducing the problem by hand.

**The change.**

- Classify each failed attempt as one of these:
  - `EXTRACTION PROBLEM`: the extracted code does not compile, but the full reply has more fence lines than expected;
  - `MODEL REFUSED`;
  - `OUTPUT CUT OFF`;
  - `SYNTAX ERROR`;
  - `TESTS FAILED`;
  - `TESTS DID NOT RUN`.
- Attempts that failed for harness reasons do not count against the model and are not given to it as a "fix this" note.
- With `--keep-replies`, save each raw reply next to the output as `<out>.attempt-N.txt`.
- Add `*.rejected` and `*.attempt-*.txt` to `.gitignore`. The replies contain only synthetic specs and code, but they are working files, not source.

### 6. Add review flags from a static check

**The problem.** Five of the twelve accepted modules needed cleanup that no test catches: stray mid-file imports, unused imports, and a silent `except` that would have hidden data loss. `palette.py` passed all 9 tests while calling the registry with the wrong path, because the tests cannot reach the real registry.

**The change.** After the tests pass, run a check that uses only the standard library's `ast` module. It prints a `REVIEW FLAGS` section in the report. The flags do not fail the run. They point the supervisor's review:

- imports that are never used, and imports below the first function or class;
- a bare `except:`, and `except` blocks whose only content is `pass`, `continue` or returning a constant;
- calls the tests probably could not reach, such as `winreg`, `ctypes`, `subprocess`, `os.system`, `socket`, `urllib`, `shutil.rmtree`, `os.remove` and `open(..., "w")`. Each is listed with its line number.

For `palette.py`, the last flag would have pointed straight at `OpenKey` and `QueryValueEx`. The project has no linter, so this check is cheaper than adding one. The supervisor still reads every file.

**On the test side,** when a module calls the OS, inject a fake for that call and assert the arguments it received. For example, a fake `winreg` that records the key path would have caught the doubled `HKEY_CURRENT_USER`.

### 7. Keep the worker's file out of the live project tree

**The risk.** In project mode, each attempt writes the worker's code straight to `--out` inside the real project and puts the original back afterwards. During this build Claude was editing files and running tests at the same time. That creates three risks:

- A test run by Claude during that time could load a broken worker file.
- The worker's checks could pick up one of Claude's half-finished edits.
- The original file exists only in memory while an attempt runs. If the process is killed hard, the worker's code stays in place and the original is lost. The repository had no commits yet, so git could not have restored it.

None of this was observed, but nothing prevented it.

**The change.**

- By default, run each attempt's checks in a temporary copy of the project. Copy only the source and test folders and the test configuration (`app/`, `tests/`, `pyproject.toml`). Use the project's `.venv` Python from its original path, and skip `.venv`, `dist` and data folders. For this project the copy takes well under a second.
- If checking in place is kept as an option, write `<out>.worker-backup` to disk before overwriting. Refuse to start if a backup from an earlier run is still there.

### 8. Log metrics from inside the script

**The problem.** Ollama returns token counts and timings with every reply. The script ignores them. `tools/run_worker.py` exists only to patch `ollama()` from outside and record those numbers, and it would break if the script were reorganised.

**The change.** Add `--log FILE`. Each attempt appends one JSON line with:

- the model and the context size;
- `prompt_eval_count` and `eval_count`;
- `load_duration`, `prompt_eval_duration` and `eval_duration`;
- `done_reason`;
- the failure category and signature from fixes 4 and 5;
- the result.

The log never includes prompts or code. Once this exists, `tools/run_worker.py` can be deleted, and `tools/delegate.sh` can pass `--log worker_logs/runs.jsonl`. `tools/worker_report.py` keeps working if the field names stay the same.

### 9. Use a spec template with examples, exact SQL and forbidden literals

**The problems.**

- In `review_parse`, both models misread one procedural sentence in the same way.
- In `goals_repo`, gemma bound the SQL parameters in the wrong order on all three attempts.
- Passing whole files with `--context` caused fix 3.

**The change.** Add a short template to `CLAUDE.md` or `worker_tasks/README.md`, and write every spec with these sections:

1. **Signature and return type,** exactly as the code should declare them.
2. **Examples as an input → output table,** including at least one edge case and one error case, instead of step-by-step prose. "Input with or without a ```` ```json ```` fence → the same list" cannot be misread the way "strip the fence, then json.loads" was.
3. **For storage code, the exact SQL with named parameters** (`:goal_id`, `:updated_utc`), so the order cannot be wrong, plus only the `CREATE TABLE` lines that the SQL uses.
4. **Forbidden literals and how to build them instead:** the code fence, control tokens such as `<think>`, and anything else in fixes 1 and 2.
5. **What not to do:** no silent `except`, no imports after the first definition, no new dependencies.

When fix 4 reports `LIKELY SPEC PROBLEM`, rewrite the spec before running another model.

### 10. Correct `SKILL.md` to match what was measured

- **gemma's speed:** `SKILL.md` says gemma4:12b takes about 40 s per attempt. On this machine the median was 67 s (61–83 s over 9 attempts), against 22 s for qwen.
- **The context default:** "Keep `--ctx` at its default" is misleading while the default grows by itself. Replace it with the ceiling from fix 3.
- **New notes:** add the fence and control-token rules (fixes 1 and 2), and the advice to pass schema lines instead of whole modules.
- **Which tasks to delegate.** The tasks that passed on the first try were all small pure functions or single queries. Storage modules with several rules failed on qwen every time.

| Kind of task | Send to |
| --- | --- |
| Small pure functions, plain queries, formatting, layout rules | qwen3.5:9b |
| Code that must contain fences or control tokens | qwen with the workaround from fix 2, or gemma |
| Storage functions with transactions or several validation rules | gemma4:12b first, or Claude |
| Anything privacy, consent or safety related (as `CLAUDE.md` already says) | Claude |

### Checking the fixes

1. Before changing the skill, copy `local_worker.py` and add the unit tests listed under fix 1 for `extract_code`, failure classification and signatures. Run them against the copy.
2. Build a small set of repeat tasks from this build's failures, using synthetic specs only. These failures can be repeated:
   - the `review_parse` fence;
   - the `reply_text` think tags;
   - `goals_repo` with the whole `db.py` as context;
   - the `timefmt` sign error.
3. Run that set before and after the changes, and compare GPU seconds and pass rates using the log from fix 8.
4. The fixes work when all of these hold:
   - Extraction never causes a syntax error.
   - The think-tag task passes on qwen with the spec workaround.
   - No attempt runs above 4,096 tokens of context without the flag.
   - A repeated failure stops after two attempts.
   - The log is written without `tools/run_worker.py`.
