"""Local Ollama runner adapter.

Talks only to a loopback Ollama server; any other host is refused, so "Local only" can never send
text off the device. Proxies are not used. Cancellation closes the connection, which stops the
stream within one chunk; a late result is never returned after cancel.
"""
import http.client
import json
import threading
from urllib.parse import urlsplit

from app.ollama_stream import build_chat_body, parse_model_list, parse_stream_line

DEFAULT_URL = "http://127.0.0.1:11434"
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class ModelError(Exception):
    """Bounded error from the local runner. `code` is one of: unavailable, model_missing, failed, malformed."""

    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code


class Cancelled(Exception):
    pass


class CancelToken:
    def __init__(self):
        self._lock = threading.Lock()
        self.cancelled = False
        self._conn = None

    def attach(self, conn):
        with self._lock:
            self._conn = conn
            if self.cancelled:
                conn.close()

    def cancel(self):
        with self._lock:
            self.cancelled = True
            if self._conn is not None:
                try:
                    if self._conn.sock is not None:
                        self._conn.sock.shutdown(2)
                except OSError:
                    pass
                self._conn.close()


class OllamaClient:
    def __init__(self, base_url=DEFAULT_URL):
        parts = urlsplit(base_url)
        if parts.scheme != "http" or parts.hostname not in LOOPBACK:
            raise ValueError("the local model runner must be on this computer (loopback address)")
        self.host = parts.hostname
        self.port = parts.port or 11434

    def _conn(self, timeout):
        return http.client.HTTPConnection(self.host, self.port, timeout=timeout)

    def list_models(self, timeout=3):
        conn = self._conn(timeout)
        try:
            conn.request("GET", "/api/tags")
            resp = conn.getresponse()
            if resp.status != 200:
                raise ModelError("failed", f"runner answered {resp.status}")
            return parse_model_list(json.loads(resp.read()))
        except (OSError, http.client.HTTPException) as e:
            raise ModelError("unavailable", "the local model runner is not running") from e
        finally:
            conn.close()

    def chat(self, model, messages, num_predict, token, temperature=0.6, num_ctx=4096, json_schema=None,
             on_text=None, connect_timeout=10, read_timeout=180):
        """Streams one reply. Returns (text, output_tokens). Raises Cancelled or ModelError."""
        body = json.dumps(build_chat_body(model, messages, num_predict, temperature, num_ctx, json_schema))
        conn = self._conn(connect_timeout)
        token.attach(conn)
        parts, output_tokens = [], None
        try:
            conn.request("POST", "/api/chat", body=body.encode("utf-8"),
                         headers={"Content-Type": "application/json"})
            if conn.sock is not None:
                conn.sock.settimeout(read_timeout)
            resp = conn.getresponse()
            if resp.status == 404:
                raise ModelError("model_missing", f"the model {model} is not installed")
            if resp.status != 200:
                raise ModelError("failed", f"runner answered {resp.status}")
            while True:
                if token.cancelled:
                    raise Cancelled()
                line = resp.readline()
                if not line:
                    break
                try:
                    chunk = parse_stream_line(line)
                except ValueError as e:
                    raise ModelError("malformed", "the runner sent an unreadable reply") from e
                if chunk is None:
                    continue
                if chunk.error:
                    code = "model_missing" if "not found" in chunk.error else "failed"
                    raise ModelError(code, chunk.error[:200])
                if chunk.content:
                    parts.append(chunk.content)
                    if on_text:
                        on_text(chunk.content)
                if chunk.done:
                    output_tokens = chunk.output_tokens
                    break
        except (OSError, http.client.HTTPException) as e:
            if token.cancelled:
                raise Cancelled() from e
            raise ModelError("unavailable", "the local model runner stopped responding") from e
        finally:
            conn.close()
        if token.cancelled:
            raise Cancelled()
        return "".join(parts), output_tokens
