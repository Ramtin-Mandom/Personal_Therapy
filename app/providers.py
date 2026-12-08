"""Remote providers for remote-assisted chat, reached only through their installed command-line clients.

Each adapter receives the approved request text on standard input and nothing else: it runs in an
empty working folder owned by the app, with the client's tools, plugins, MCP servers and user settings
turned off, so the model has no way to open Reflection's database, files, credentials or Schedule
Maxing. One provider conversation is kept per Reflection session: the first send creates it and every
later send or retry resumes that same conversation. A replacement is never created silently.

A yapping turn (`web_search=True`, `schema=None`) is plain conversation: the only tool it gets is the
provider's own web search (Claude Code's WebSearch, Codex's live web search), and the answer is plain text.

Verified on 2026-12-06 against official docs and the installed clients (Claude Code 2.1.334,
codex-cli 0.174.0-alpha.17), including a synthetic canary-file test and a resume test for each model.
"""
import glob
import json
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass

from app.ollama_client import Cancelled

CLAUDE_HANDLING = ("Sent with your Claude login through Claude Code. Claude Code keeps the conversation as a "
                   "plaintext transcript on this computer (in your user folder under .claude\\projects) for 30 "
                   "days by default so it can be resumed. Anthropic's retention depends on your account: for "
                   "consumer plans 30 days, or up to 5 years if you allow your chats to be used for training.")
CODEX_HANDLING = ("Sent with your ChatGPT login through the Codex app's command-line client. Codex keeps the "
                  "conversation on this computer so it can be resumed. OpenAI's documentation does not state how "
                  "long Codex conversations are kept or whether they are used for training when you sign in "
                  "with ChatGPT; check your ChatGPT data controls.")


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    vendor: str
    client: str             # "claude" or "codex"
    model: str
    effort: str
    session_only_ok: bool   # remote use allowed for session-only chats (documented handling)
    handling: str
    session_only_note: str


SPECS = (
    ProviderSpec("claude-opus-5-5", "Claude Opus 5.5 · medium effort", "Anthropic", "claude", "claude-opus-5-5",
                 "medium", True, CLAUDE_HANDLING,
                 "Session only controls what Reflection stores. Claude Code still keeps its own transcript of "
                 "the redacted conversation on this computer for 30 days, and Anthropic keeps it per your account."),
    ProviderSpec("claude-sonnet-5-5", "Claude Sonnet 5.5 · medium effort", "Anthropic", "claude",
                 "claude-sonnet-5-5", "medium", True, CLAUDE_HANDLING,
                 "Session only controls what Reflection stores. Claude Code still keeps its own transcript of "
                 "the redacted conversation on this computer for 30 days, and Anthropic keeps it per your account."),
    ProviderSpec("codex-gpt-6.2-sol", "Codex GPT-6.2 Sol · medium reasoning", "OpenAI", "codex", "gpt-6.2-sol",
                 "medium", False, CODEX_HANDLING,
                 "Not available for session-only chats: how long Codex keeps conversations is not documented."),
)


def spec(provider_id):
    return next((s for s in SPECS if s.id == provider_id), None)


@dataclass(frozen=True)
class Availability:
    ok: bool
    reason: str = ""
    version: str = ""


@dataclass(frozen=True)
class RemoteResult:
    data: dict
    conversation_id: str


class ProviderError(Exception):
    """`code`: unavailable, continuation (cannot resume), exists (ID already used), unknown (it may have been
    received), model_mismatch, malformed, tool_use, failed."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


class RunTimeout(Exception):
    pass


# ---------------------------------------------------------------- running a client

class _ProcessHandle:
    """Lets the app's CancelToken stop a client: cancel() closes the 'connection', here the process."""
    sock = None

    def __init__(self, proc):
        self.proc = proc

    def close(self):
        try:
            self.proc.kill()
        except OSError:
            pass


class SubprocessRunner:
    def run(self, args, stdin_text, cwd, token, timeout, on_line=None):
        """Runs a client with the request on stdin. Returns (exit code, stdout, stderr).
        Raises Cancelled when stopped and RunTimeout when it takes too long."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("REFLECTION_")}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=cwd, env=env, text=True, encoding="utf-8", errors="replace", creationflags=flags)
        token.attach(_ProcessHandle(proc))
        timed_out = threading.Event()
        timer = threading.Timer(timeout, lambda: (timed_out.set(), _ProcessHandle(proc).close()))
        timer.start()
        err_parts = []
        err_thread = threading.Thread(target=lambda: err_parts.append(proc.stderr.read()), daemon=True)
        err_thread.start()
        out_parts = []
        try:
            try:
                proc.stdin.write(stdin_text)
                proc.stdin.close()
            except OSError:
                pass
            for line in proc.stdout:
                out_parts.append(line)
                if on_line:
                    on_line(line.rstrip("\n"))
            proc.wait()
            err_thread.join(5)
        finally:
            timer.cancel()
        if token.cancelled:
            raise Cancelled()
        if timed_out.is_set():
            raise RunTimeout()
        return proc.returncode, "".join(out_parts), "".join(err_parts)


def find_claude():
    found = shutil.which("claude")
    if found:
        return found
    candidate = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe")
    return candidate if os.path.isfile(candidate) else None


def find_codex():
    found = shutil.which("codex")
    if found:
        return found
    base = os.environ.get("LOCALAPPDATA", "")
    hits = sorted(glob.glob(os.path.join(base, "OpenAI", "Codex", "bin", "*", "codex.exe")), key=os.path.getmtime)
    return hits[-1] if hits else None


def codex_model_supported(cache_path, model, effort):
    """Checks the installed Codex client's own model list for this model and effort."""
    try:
        with open(cache_path, encoding="utf-8") as f:
            models = json.load(f).get("models", [])
    except (OSError, ValueError):
        return False, "Codex's model list was not found. Open the Codex app once to refresh it."
    m = next((x for x in models if isinstance(x, dict) and x.get("slug") == model), None)
    if m is None:
        return False, f"The installed Codex client does not offer {model}."
    levels = {lvl.get("effort") for lvl in m.get("supported_reasoning_levels", []) if isinstance(lvl, dict)}
    if effort not in levels:
        return False, f"{model} does not support {effort} reasoning in the installed Codex client."
    return True, ""


def _version(runner, exe, cwd):
    from app.ollama_client import CancelToken
    code, out, err = runner.run([exe, "--version"], "", cwd, CancelToken(), 20)
    if code != 0:
        raise ProviderError("unavailable", (err or out).strip()[:200])
    return out.strip().splitlines()[0] if out.strip() else ""


# ---------------------------------------------------------------- adapters

# Claude Code's own system prompt is for coding; a yapping turn, which has no app header, gets this instead.
CLAUDE_PLAIN_SYSTEM = "You are Claude, talking with the user."


class ClaudeAdapter:
    def __init__(self, provider_spec, runner=None, exe="auto"):
        self.spec = provider_spec
        self.runner = runner or SubprocessRunner()
        self.exe = find_claude() if exe == "auto" else exe

    def check(self):
        if not self.exe:
            return Availability(False, "Claude Code is not installed (the claude command was not found).")
        try:
            return Availability(True, "", _version(self.runner, self.exe, os.path.expanduser("~")))
        except (ProviderError, OSError, RunTimeout, Cancelled) as e:
            return Availability(False, f"Claude Code did not start: {e}")

    def send(self, *, conversation_id, create, prompt, system, schema, cwd, token, timeout=300,
             on_conversation=None, web_search=False, effort=None):
        s = self.spec
        tools = ["--tools", "WebSearch", "--allowedTools", "WebSearch"] if web_search else ["--tools", ""]
        args = [self.exe, "-p", "--model", s.model, "--effort", effort or s.effort, *tools, "--strict-mcp-config",
                "--mcp-config", '{"mcpServers":{}}', "--setting-sources", "", "--disable-slash-commands",
                "--output-format", "json", "--system-prompt", system or CLAUDE_PLAIN_SYSTEM]
        if schema is not None:
            args += ["--json-schema", json.dumps(schema)]
        args += ["--session-id", conversation_id] if create else ["--resume", conversation_id]
        try:
            code, out, err = self.runner.run(args, prompt, cwd, token, timeout)
        except RunTimeout:
            raise ProviderError("unknown", "Claude did not answer in time; it may have received the message")
        except OSError as e:
            raise ProviderError("unavailable", f"Claude Code could not be started: {e}") from e
        text = f"{out}\n{err}"
        if "No conversation found" in text:
            raise ProviderError("continuation", "Claude could not find this session's conversation")
        if "already in use" in text:
            raise ProviderError("exists", "this session's Claude conversation already exists")
        try:
            result = json.loads(out)
        except ValueError:
            if code != 0:
                raise ProviderError("failed", (err or out).strip()[:300] or "Claude Code failed")
            raise ProviderError("malformed", "Claude Code returned an unreadable answer")
        if result.get("is_error") or code != 0:
            raise ProviderError("failed", str(result.get("result") or err or "Claude Code failed")[:300])
        used = list((result.get("modelUsage") or {}).keys())
        if s.model not in used:
            raise ProviderError("model_mismatch", f"Claude answered with {', '.join(used) or 'an unknown model'}")
        if result.get("session_id") not in (None, conversation_id):
            raise ProviderError("continuation", "Claude answered in a different conversation")
        if schema is None:
            text = result.get("result")
            if not isinstance(text, str) or not text.strip():
                raise ProviderError("malformed", "Claude returned an empty answer")
            return RemoteResult({"answer": text}, conversation_id)
        data = result.get("structured_output")
        if not isinstance(data, dict):
            raise ProviderError("malformed", "Claude did not return the structured reply")
        return RemoteResult(data, conversation_id)


CODEX_OFF = ("shell_tool", "apps", "plugins", "browser_use", "browser_use_external", "computer_use",
             "in_app_browser", "image_generation", "hooks", "multi_agent", "memories")
CODEX_ALLOWED_ITEMS = {"agent_message", "reasoning"}
CODEX_HARMLESS_MCP = {("codex", "list_mcp_resources"), ("codex", "list_mcp_resource_templates")}


class CodexAdapter:
    def __init__(self, provider_spec, runner=None, exe="auto", schema_dir=None, cache_path=None):
        self.spec = provider_spec
        self.runner = runner or SubprocessRunner()
        self.exe = find_codex() if exe == "auto" else exe
        self.schema_dir = schema_dir
        self.cache_path = cache_path or os.path.join(os.path.expanduser("~"), ".codex", "models_cache.json")

    def check(self):
        if not self.exe:
            return Availability(False, "The Codex app's command-line client was not found.")
        ok, why = codex_model_supported(self.cache_path, self.spec.model, self.spec.effort)
        if not ok:
            return Availability(False, why)
        try:
            return Availability(True, "", _version(self.runner, self.exe, os.path.expanduser("~")))
        except (ProviderError, OSError, RunTimeout, Cancelled) as e:
            return Availability(False, f"Codex did not start: {e}")

    def _schema_file(self, schema):
        folder = self.schema_dir or os.path.join(os.environ.get("TEMP", "."), "reflection-schema")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "reply-schema.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(schema, f)
        return path

    def send(self, *, conversation_id, create, prompt, system, schema, cwd, token, timeout=300,
             on_conversation=None, web_search=False, effort=None):
        s = self.spec
        search = "live" if web_search else "disabled"
        common = ["--json", "-m", s.model, "-c", f'model_reasoning_effort="{effort or s.effort}"', "-c", f'web_search="{search}"']
        for feature in CODEX_OFF:
            common += ["--disable", feature]
        common += ["--skip-git-repo-check", "--ignore-user-config", "--ignore-rules"]
        if schema is not None:
            common += ["--output-schema", self._schema_file(schema)]
        if create:
            args = [self.exe, "exec"] + common + ["--sandbox", "read-only", "-C", cwd, "-"]
        else:
            args = [self.exe, "exec", "resume", conversation_id] + common + ["-"]
        state = {"thread": None}

        def on_line(line):
            try:
                event = json.loads(line)
            except ValueError:
                return
            if event.get("type") == "thread.started" and not state["thread"]:
                state["thread"] = event.get("thread_id")
                if create and on_conversation and state["thread"]:
                    on_conversation(state["thread"])

        # Codex has no separate system prompt: the app-owned header, if any, leads every request.
        stdin = f"{system}\n\n{prompt}" if system else prompt
        try:
            code, out, err = self.runner.run(args, stdin, cwd, token, timeout, on_line=on_line)
        except RunTimeout:
            if state["thread"] or not create:
                raise ProviderError("unknown", "Codex did not answer in time; it may have received the message")
            raise ProviderError("failed", "Codex did not start the conversation in time")
        except OSError as e:
            raise ProviderError("unavailable", f"Codex could not be started: {e}") from e
        events = []
        for line in out.splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                continue
        thread = next((e.get("thread_id") for e in events if e.get("type") == "thread.started"), None)
        if not create and thread and thread != conversation_id:
            raise ProviderError("continuation", "Codex answered in a different conversation")
        for e in events:
            if e.get("type") in ("turn.failed", "error"):
                msg = (e.get("error") or {}).get("message") if isinstance(e.get("error"), dict) else e.get("message")
                if not create and "not found" in str(msg).lower():
                    raise ProviderError("continuation", "Codex could not find this session's conversation")
                raise ProviderError("failed", str(msg or "Codex failed")[:300])
        items = [e["item"] for e in events if e.get("type") == "item.completed" and isinstance(e.get("item"), dict)]
        for it in items:
            kind = it.get("type")
            if kind in CODEX_ALLOWED_ITEMS or (web_search and kind == "web_search"):
                continue
            if kind == "mcp_tool_call" and (it.get("server"), it.get("tool")) in CODEX_HARMLESS_MCP:
                continue
            raise ProviderError("tool_use", f"Codex tried to use a tool ({kind}); the answer was not used")
        if code != 0:
            raise ProviderError("failed", (err or "Codex failed").strip()[:300])
        messages = [it.get("text", "") for it in items if it.get("type") == "agent_message"]
        if schema is None:
            if not messages or not messages[-1].strip():
                raise ProviderError("malformed", "Codex returned an empty answer")
            return RemoteResult({"answer": messages[-1]}, thread or conversation_id)
        try:
            data = json.loads(messages[-1])
        except (IndexError, ValueError):
            raise ProviderError("malformed", "Codex did not return the structured reply")
        if not isinstance(data, dict):
            raise ProviderError("malformed", "Codex did not return the structured reply")
        return RemoteResult(data, thread or conversation_id)


def adapter_for(provider_id, runner=None):
    s = spec(provider_id)
    if s is None:
        raise ProviderError("unavailable", f"unknown provider {provider_id!r}")
    return (ClaudeAdapter if s.client == "claude" else CodexAdapter)(s, runner=runner)
