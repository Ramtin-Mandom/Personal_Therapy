"""Phone access: a small HTTP JSON server that a phone logs in to with the account's password.

It runs only while the user has started it in Settings → Phone access, listens on this computer's network
addresses (port 8765 by default) and stops when the app closes. Every route except login needs a bearer token
(`app/phone_auth.py`). Requests are served on the server's threads but never touch the controller there: each
one is handed to the UI thread through `Bridge` and waits for its result.

Plain HTTP: on the home network the password and chats travel unencrypted. Outside it, use an encrypted
private network such as Tailscale; never forward the port on the router. Nothing about requests is logged.

Routes (JSON in and out):
  POST /api/login {username, password}            -> {token, username, expires_in}
  POST /api/logout
  GET  /api/sessions                               -> {sessions: [...]}
  GET  /api/sessions/<id>?since=<version>&wait=<s> -> session view + version (waits for a change when since is
                                                      the current version)
  POST /api/sessions/<id|new>/messages {text, feeling?, depth?, approach?, style?, context_ids?, mode? (new only)}
  POST /api/sessions/<id>/options {feeling?, depth?, approach?, style?, context_ids?, route?}
  POST /api/sessions/<id>/approve {remove?: [block keys]} | /decline   -> a remote request waiting for the phone
  POST /api/sessions/<id>/stop | /end | /continue | /undo
  GET  /api/planning                               -> {contexts, goals}
  POST /api/milestones/<id> {met}                  -> the goal's progress
  GET  /api/settings                               -> approaches, default approach, model and installed models
  POST /api/settings {default_approach?, model?}   -> the same
"""
import json
import queue
import re
import socket
import threading
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from app.phone_auth import LoginThrottle, TokenBook

DEFAULT_PORT = 8765
MAX_BODY = 64 * 1024
MAX_WAIT = 25
CALL_TIMEOUT = 30
SESSION_PATH = re.compile(r"^/api/sessions/([A-Za-z0-9_-]{1,64})(?:/(messages|options|stop|end|continue|undo|approve|decline))?$")
MILESTONE_PATH = re.compile(r"^/api/milestones/([A-Za-z0-9_-]{1,64})$")


class Unavailable(RuntimeError):
    """The app is closing or the server stopped."""


class Bridge:
    """Hands work from server threads to the UI thread, and tells waiting requests when something changed."""

    def __init__(self):
        self._queue = queue.Queue()
        self._cond = threading.Condition()
        self.version = 0
        self.closed = False

    def call(self, fn, timeout=CALL_TIMEOUT, changes=True):
        """From a server thread: runs fn() on the UI thread (at its next drain) and returns its result.
        changes=False for a read, which doesn't wake waiting requests."""
        if self.closed:
            raise Unavailable()
        fut = Future()
        self._queue.put((fn, fut, changes))
        try:
            return fut.result(timeout)
        except FutureTimeout:
            fut.cancel()
            raise Unavailable() from None

    def drain(self):
        """On the UI thread: runs the waiting calls. Returns True when any that may change data ran."""
        changed = False
        while True:
            try:
                fn, fut, changes = self._queue.get_nowait()
            except queue.Empty:
                break
            if not fut.set_running_or_notify_cancel():
                continue
            changed = changed or changes
            try:
                fut.set_result(fn())
            except BaseException as e:  # noqa: BLE001 - handed back to the request
                fut.set_exception(e)
        if changed:
            self.changed()
        return changed

    def changed(self):
        with self._cond:
            self.version += 1
            self._cond.notify_all()

    def current_version(self):
        with self._cond:
            return self.version

    def wait_change(self, since, timeout):
        with self._cond:
            self._cond.wait_for(lambda: self.version != since or self.closed, timeout)

    def close(self):
        with self._cond:
            self.closed = True
            self._cond.notify_all()
        while True:
            try:
                _, fut, _ = self._queue.get_nowait()
            except queue.Empty:
                break
            if fut.set_running_or_notify_cancel():
                fut.set_exception(Unavailable())


def lan_addresses():
    """This computer's IPv4 addresses that other devices can reach (not loopback)."""
    found = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    try:   # the address of the default route, without sending anything
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith(("127.", "0.", "169.254.")))


class PhoneServer:
    def __init__(self, api, bridge, account, host="0.0.0.0", port=DEFAULT_PORT, throttle=None, tokens=None):
        self.api, self.bridge, self.account = api, bridge, account
        self.host, self.requested_port = host, port
        self.throttle = throttle or LoginThrottle()
        self.tokens = tokens or TokenBook()
        self._httpd = None
        self._thread = None

    @property
    def running(self):
        return self._httpd is not None

    @property
    def port(self):
        return self._httpd.server_address[1] if self._httpd else None

    def start(self):
        """Binds and serves in the background. Raises OSError when the port can't be used."""
        if self._httpd is not None:
            return
        handler = type("Handler", (_Handler,), {"server_app": self})
        httpd = ThreadingHTTPServer((self.host, self.requested_port), handler)
        httpd.daemon_threads = True
        httpd.block_on_close = False    # Stop never waits for a phone's open keep-alive connection
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.5},
                                        name="phone-server", daemon=True)
        self._thread.start()

    def stop(self):
        httpd, self._httpd = self._httpd, None
        self.tokens.revoke_all()
        self.bridge.close()
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()


class _Handler(BaseHTTPRequestHandler):
    server_app = None          # set per server in PhoneServer.start
    protocol_version = "HTTP/1.1"
    server_version = "Reflection"
    sys_version = ""
    timeout = 60               # a slow or idle client can't hold a thread forever

    def log_message(self, *args):    # nothing about requests is logged
        pass

    def send_error(self, code, message=None, explain=None):
        """Malformed requests and unsupported methods get the same short JSON error as everything else."""
        self.close_connection = True
        self._error(405 if code == 501 else code, "Not allowed." if code == 501 else "Bad request.")

    # ------------------------------------------------------------------ plumbing
    def _reply(self, status, body=None, headers=None):
        data = json.dumps(body if body is not None else {}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status, message, headers=None):
        self._reply(status, {"error": message}, headers)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            self.close_connection = True
            raise _HttpError(413, "The request is too large.")
        raw = self.rfile.read(length) if length else b""
        if not raw.strip():
            return {}
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _HttpError(400, "The request isn't valid JSON.") from None
        if not isinstance(body, dict):
            raise _HttpError(400, "The request isn't valid JSON.")
        return body

    def _token(self):
        auth = self.headers.get("Authorization") or ""
        return auth[7:].strip() if auth.lower().startswith("bearer ") else ""

    def _user(self):
        user = self.server_app.tokens.check(self._token())
        if user is None:
            raise _HttpError(401, "Log in first.")
        return user

    def _call(self, fn, changes=True):
        app = self.server_app
        try:
            return app.bridge.call(fn, changes=changes)
        except KeyError:
            raise _HttpError(404, "That session isn't on the PC.") from None
        except ValueError as e:
            raise _HttpError(400, str(e)) from None
        except Unavailable:
            raise _HttpError(503, "The app on the PC is busy or closing. Try again.") from None
        except RuntimeError as e:
            raise _HttpError(409, str(e)) from None

    def _handle(self, method):
        if not self.server_app.running:            # a connection opened before Stop
            self.close_connection = True
            return self._error(503, "The phone server is stopped.")
        try:
            url = urlsplit(self.path)
            body = self._body() if method == "POST" else {}
            self._route(method, url.path, parse_qs(url.query), body)
        except _HttpError as e:
            self._error(e.status, e.message, e.headers)
        except Exception:  # noqa: BLE001 - never leak details to the client
            self._error(500, "Something went wrong on the PC.")

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    # ------------------------------------------------------------------ routes
    def _route(self, method, path, query, body):
        app = self.server_app
        if path == "/api/login" and method == "POST":
            return self._login(body)
        self._user()
        if path == "/api/logout" and method == "POST":
            app.tokens.revoke(self._token())
            return self._reply(200, {})
        if path == "/api/sessions" and method == "GET":
            return self._reply(200, {"sessions": self._call(app.api.list_sessions, changes=False)})
        if path == "/api/planning" and method == "GET":
            return self._reply(200, self._call(app.api.planning, changes=False))
        if path == "/api/settings" and method == "GET":
            return self._reply(200, self._call(app.api.settings, changes=False))
        if path == "/api/settings" and method == "POST":
            return self._reply(200, self._call(lambda: app.api.set_settings(body.get("default_approach"),
                                                                            body.get("model"))))
        m = MILESTONE_PATH.match(path)
        if m and method == "POST":
            return self._reply(200, self._call(lambda: app.api.set_milestone(m.group(1), body.get("met"))))
        m = SESSION_PATH.match(path)
        if not m:
            raise _HttpError(404, "Not found.")
        sid, action = m.group(1), m.group(2)
        if method == "GET" and action is None:
            return self._session(sid, query)
        if method != "POST" or action is None:
            raise _HttpError(405, "Not allowed.")
        if action == "messages":
            result = self._call(lambda: app.api.send(None if sid == "new" else sid, body.get("text"),
                                                     body.get("feeling"), body.get("depth"),
                                                     body.get("context_ids"), body.get("approach"),
                                                     body.get("mode"), body.get("style"), body.get("route")))
        elif action == "options":
            result = self._call(lambda: app.api.set_options(sid, body.get("feeling"), body.get("depth"),
                                                            body.get("context_ids"), body.get("approach"),
                                                            body.get("style"), body.get("route")))
        elif action == "approve":
            result = self._call(lambda: app.api.approve(sid, body.get("remove", [])))
        elif action == "decline":
            result = self._call(lambda: app.api.decline(sid))
        elif action == "undo":
            result = self._call(lambda: app.api.undo(sid))
        elif action == "stop":
            result = self._call(lambda: app.api.stop(sid))
        elif action == "end":
            result = self._call(lambda: app.api.end(sid))
        else:
            result = self._call(lambda: app.api.continue_session(sid))
        return self._reply(200, result)

    def _session(self, sid, query):
        app = self.server_app
        try:
            wait = min(MAX_WAIT, max(0.0, float(query.get("wait", ["0"])[0])))
            since = int(query["since"][0]) if "since" in query else None
        except ValueError:
            raise _HttpError(400, "Bad wait or since.") from None
        if since is not None and wait and since == app.bridge.current_version():
            app.bridge.wait_change(since, wait)
        version = app.bridge.current_version()
        view = self._call(lambda: app.api.session_view(sid), changes=False)
        return self._reply(200, {**view, "version": version})

    def _login(self, body):
        app = self.server_app
        address = self.client_address[0]
        wait = app.throttle.retry_after(address)
        if wait:
            raise _HttpError(429, "Too many wrong passwords. Try again later.", {"Retry-After": str(wait)})
        username, password = body.get("username"), body.get("password")
        if not isinstance(username, str) or not isinstance(password, str) or \
                not app.account.verify(username, password):
            app.throttle.failed(address)
            raise _HttpError(401, "Wrong username or password.")
        app.throttle.succeeded(address)
        name = app.account.username()
        return self._reply(200, {"token": app.tokens.issue(name), "username": name,
                                 "expires_in": app.tokens.ttl})


class _HttpError(Exception):
    def __init__(self, status, message, headers=None):
        super().__init__(message)
        self.status, self.message, self.headers = status, message, headers

