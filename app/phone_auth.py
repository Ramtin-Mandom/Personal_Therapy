"""Phone access: the account a phone logs in with, its login tokens and a throttle on wrong passwords.

The account is a username and a salted PBKDF2-SHA256 hash of its password, kept in Windows Credential Manager
(`app/secret_store.py`) like the other credentials: never in the reflection database, its exports or backups.
There is one account for now (the owner); the stored shape leaves room for more later.

A successful login gives a random bearer token that expires after `TOKEN_TTL` seconds. Only a SHA-256 of each
token is kept, in memory: stopping the server or changing the password ends every login.
"""
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import OrderedDict, deque

SECRET_NAME = "phone_account"
ITERATIONS = 600_000
MIN_PASSWORD = 8
MAX_PASSWORD = 256
MAX_USERNAME = 64
TOKEN_TTL = 12 * 3600


def _norm(username):
    return (username or "").strip().casefold()


def _hash(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)


class PhoneAccount:
    def __init__(self, secrets_store, iterations=ITERATIONS):
        self.store = secrets_store
        self.iterations = iterations

    def _load(self):
        raw = self.store.get(SECRET_NAME)
        if not raw:
            return None
        try:
            saved = json.loads(raw)
            return {"username": saved["username"], "salt": bytes.fromhex(saved["salt"]),
                    "hash": bytes.fromhex(saved["hash"]), "iterations": int(saved["iterations"])}
        except (ValueError, KeyError, TypeError):
            return None

    def username(self):
        saved = self._load()
        return saved["username"] if saved else None

    def set(self, username, password):
        """Creates or replaces the account. Raises ValueError for an unusable username or a weak password."""
        name = (username or "").strip()
        if not name or len(name) > MAX_USERNAME or any(not ch.isprintable() for ch in name):
            raise ValueError(f"Choose a username of 1 to {MAX_USERNAME} ordinary characters.")
        if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
            raise ValueError(f"Choose a password of at least {MIN_PASSWORD} characters.")
        salt = secrets.token_bytes(16)
        self.store.set(SECRET_NAME, json.dumps({"username": name, "salt": salt.hex(), "iterations": self.iterations,
                                                "hash": _hash(password, salt, self.iterations).hex()}))

    def verify(self, username, password):
        saved = self._load()
        if not isinstance(password, str) or len(password) > MAX_PASSWORD:
            return False
        if saved is None:
            _hash(password, b"\0" * 16, self.iterations)      # similar time whether or not an account exists
            return False
        ok = hmac.compare_digest(_hash(password, saved["salt"], saved["iterations"]), saved["hash"])
        return ok and hmac.compare_digest(_norm(username).encode(), _norm(saved["username"]).encode())

    def clear(self):
        self.store.delete(SECRET_NAME)


class TokenBook:
    """Bearer tokens for logged-in phones, in memory only."""

    def __init__(self, ttl=TOKEN_TTL, limit=20, clock=time.monotonic):
        self.ttl, self.limit, self.clock = ttl, limit, clock
        self._tokens = OrderedDict()       # sha256(token) -> (username, expires)
        self._lock = threading.Lock()

    @staticmethod
    def _key(token):
        return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()

    def issue(self, username):
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._tokens[self._key(token)] = (username, self.clock() + self.ttl)
            while len(self._tokens) > self.limit:
                self._tokens.popitem(last=False)
        return token

    def check(self, token):
        """The username a token belongs to, or None when it is unknown or expired."""
        if not token:
            return None
        key = self._key(token)
        with self._lock:
            entry = self._tokens.get(key)
            if entry is None:
                return None
            if entry[1] <= self.clock():
                del self._tokens[key]
                return None
            return entry[0]

    def revoke(self, token):
        with self._lock:
            self._tokens.pop(self._key(token or ""), None)

    def revoke_all(self):
        with self._lock:
            self._tokens.clear()


class LoginThrottle:
    """Refuses logins for a while after repeated wrong passwords: per address, and overall so that
    changing addresses doesn't help."""

    def __init__(self, per_address=5, overall=30, window=600, clock=time.monotonic):
        self.per_address, self.overall, self.window, self.clock = per_address, overall, window, clock
        self._by_address = {}
        self._all = deque()
        self._lock = threading.Lock()

    def _trim(self, q, now):
        while q and q[0] <= now - self.window:
            q.popleft()

    def retry_after(self, address):
        """Seconds until this address may try again; 0 when it may try now."""
        now = self.clock()
        with self._lock:
            waits = []
            q = self._by_address.get(address)
            if q is not None:
                self._trim(q, now)
                if len(q) >= self.per_address:
                    waits.append(q[0] + self.window - now)
                if not q:
                    del self._by_address[address]
            self._trim(self._all, now)
            if len(self._all) >= self.overall:
                waits.append(self._all[0] + self.window - now)
            return max(1, int(max(waits)) + 1) if waits else 0

    def failed(self, address):
        now = self.clock()
        with self._lock:
            self._by_address.setdefault(address, deque()).append(now)
            self._all.append(now)

    def succeeded(self, address):
        with self._lock:
            self._by_address.pop(address, None)
