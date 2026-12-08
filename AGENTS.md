# Project instructions

These rules apply across the local-first reflection app repository. Read the relevant sections of `README.md`, `roadmap.md`, `architecture.md`, `decision.md` and `UI design.md` when present. Work within the requested milestone and use the repository's existing commands and conventions.

## Project at a glance

- **Status:** 0.2 in progress. Local chat via Ollama, both storage modes, session settings with ten guided reflection approaches, reusable contexts, goals with milestones and Achievements, End session as a commit to contexts and goals (with undo), help card, export, backup, restore and scoped deletion work. Remote-assisted chat runs through the installed Claude Code and Codex clients after a reviewed preview (no redaction), with the provider's web search as the only tool. The local model routes every message (`app/router.py`, `app/routing_flow.py`): the answering model writes the answer, a message for Dot and goal changes in one JSON format, and the app splits it. Goal changes become cards the user confirms; the message for Dot is sent to their Slack DM with Dot right away (`app/dot_flow.py`, `app/slack_dot.py`), though Dot currently ignores app-posted messages (see README); local voice dictation fills the composer (`app/dictation.py`). A session's mode is formal (reflection) or yapping (topics for fun, `app/yapping.py`): yapping isn't routed, its prompt is a short layout guide plus the style and depth, remote yapping runs at high effort, and Close session writes nothing. An optional phone server, started from Settings → Phone access, lets the Android app (`android-app/`) log in with a password and use the PC's sessions, contexts and goals, which stay on the PC (`app/phone_server.py`, `app/phone_api.py`, `app/phone_auth.py`). Schedule Maxing is not connected yet (see `roadmap.md`).
- **Stack:** a Windows desktop app in Python 3.12 with Tk/ttk and SQLite, packaged with PyInstaller (see `architecture.md` and `decision.md`). Code lives in `app/` (UI in `app/ui/`), tests in `tests/`.
- **Boundaries:** the UI renders plain text and sends typed intents to an application controller. Only the controller owns the reflection database. A background worker runs slow operations and posts results to the UI thread. Model runners and the scheduler client stay outside each other and outside the UI.
- **Schedule Maxing** is the user's separate scheduling app, local or hosted. This app reaches it only through its HTTP API, read-only in the first release. It never opens or inspects Schedule Maxing's database.

## Commands

Run from the repository root in PowerShell.

- Set up: `py -3.12 -m venv .venv` then `.venv\Scripts\python -m pip install pytest pyinstaller pillow sounddevice faster-whisper`
- One test file: `.venv\Scripts\python -m pytest tests\test_context.py -q`
- Unit tests: `.venv\Scripts\python -m pytest -q -m "not integration"`
- Integration tests: `.venv\Scripts\python -m pytest -q -m integration`
- Run the app: `.venv\Scripts\python -m app` (needs Ollama running for replies; writing without a reply works without it). Set `REFLECTION_DATA_DIR` to a temporary folder to use synthetic data instead of the real profile.
- Refresh artwork after changing `logos/`: `.venv\Scripts\python tools\prepare_assets.py`
- Build the exe: `.venv\Scripts\pyinstaller --noconfirm Reflection.spec` (output `dist\Reflection.exe`)
- Delegate a worker task with metrics: `bash tools/delegate.sh LABEL --task-file worker_tasks\x.md --tests tests\test_x.py --out app\x.py` (logs to `worker_logs/`)
- No linter is configured.

## Development and testing

- Build in small, usable slices through the normal application entry points. Reuse existing code and keep changes focused.
- During implementation, use focused unit tests only. Add the smallest set that covers changed logic and meaningful edge cases. Run the affected unit tests rather than the entire suite on every edit.
- When a feature is complete, add and run targeted integration tests for the component boundaries that feature uses. Use temporary storage, synthetic data, and fake provider or Schedule Maxing endpoints where appropriate.
- Run end-to-end tests only when the user explicitly asks. Avoid commands that implicitly include an E2E suite. Report which tests ran and any failures or checks that could not run.

## System design and UI

- Keep clear boundaries between UI, session and memory logic, storage, model providers, and Schedule Maxing. Keep a feature's code together where practical. Add an interface or module only when it isolates a real boundary or makes a likely extension easier.
- Give each screen a clear purpose and a primary action. Put infrequent settings and advanced actions in secondary views. Reuse existing components, labels and interaction patterns.
- Keep the UI responsive and preserve usable content while background work runs. Use one status indicator per operation and offer cancellation for long operations.
- Skip redundant loading screens, speculative preloads, repeated polling and duplicate validation. Keep checks at the boundaries that protect data integrity, privacy or correctness.

## Performance and background work

- Watch startup cost and repeated network, disk or CPU work, and fix obvious waste first.
- Keep the simpler execution path when it meets the need. Use bounded threads or async I/O for blocking I/O, and multiprocessing only for measured CPU-heavy work. Keep UI updates on the UI thread. Any background work defines its cancellation, error propagation and shutdown.
- Measure a suspected bottleneck before adding concurrency or a cache. A cache defines its freshness and invalidation, including when source data is edited or deleted, and keeps sensitive data inside the intended storage boundary.

## Private data and integrations

- Use synthetic data in fixtures, examples, and diagnostics. Keep real sessions, memory, credentials, databases, exports and outbound prompts out of Git and logs.
- Preserve local-only behavior and explicit choice before sending private context to a remote provider. End session commits to contexts and goals without per-item approval but must stay reversible (undo) and local; keep Schedule Maxing write approval in the app. Use supported Schedule Maxing interfaces and leave its database under its control.

## Documentation

- Update the relevant documentation in the same change whenever a permanent implementation change affects behavior, setup, workflows, data, or design. Keep docs aligned with what the app actually does.
- Use `README.md` for setup and user workflows, `roadmap.md` for milestone status, `architecture.md` for boundaries and data flows, and `decision.md` for lasting design decisions and their rationale. Update only the files the change affects.
