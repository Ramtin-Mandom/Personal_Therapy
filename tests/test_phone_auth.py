"""Phone access account, login tokens and the login throttle. Synthetic credentials only."""
import json

import pytest

from app.phone_auth import LoginThrottle, PhoneAccount, TokenBook
from app.secret_store import MemoryStore

FAST = 1000   # PBKDF2 iterations for tests; the app uses phone_auth.ITERATIONS


def account():
    return PhoneAccount(MemoryStore(), iterations=FAST)


def test_no_account_until_set():
    acc = account()
    assert acc.username() is None
    assert acc.verify("me", "correct horse") is False


def test_set_and_verify():
    acc = account()
    acc.set("Me", "correct horse")
    assert acc.username() == "Me"
    assert acc.verify("Me", "correct horse")
    assert acc.verify("  me ", "correct horse")          # username ignores case and outer spaces
    assert not acc.verify("me", "correct hors")
    assert not acc.verify("someone", "correct horse")
    assert not acc.verify("me", "")


def test_password_is_stored_as_salted_hash_only():
    store = MemoryStore()
    PhoneAccount(store, iterations=FAST).set("me", "correct horse")
    raw = store.get("phone_account")
    assert "correct horse" not in raw
    saved = json.loads(raw)
    assert set(saved) == {"username", "salt", "hash", "iterations"}
    other = MemoryStore()
    PhoneAccount(other, iterations=FAST).set("me", "correct horse")
    assert json.loads(other.get("phone_account"))["hash"] != saved["hash"]     # a new salt each time


@pytest.mark.parametrize("username,password", [
    ("", "correct horse"), ("   ", "correct horse"), ("me", "short"), ("me", "x" * 257), ("u" * 65, "correct horse"),
    ("m\ne", "correct horse"), ("m\te", "correct horse"),
])
def test_rejects_weak_or_odd_credentials(username, password):
    with pytest.raises(ValueError):
        account().set(username, password)


def test_replacing_and_clearing():
    acc = account()
    acc.set("me", "first password")
    acc.set("me", "second password")
    assert not acc.verify("me", "first password")
    assert acc.verify("me", "second password")
    acc.clear()
    assert acc.username() is None
    assert not acc.verify("me", "second password")


def test_tokens_issue_check_expire_and_revoke():
    now = [1000.0]
    book = TokenBook(ttl=60, clock=lambda: now[0])
    t = book.issue("me")
    assert len(t) >= 40
    assert book.check(t) == "me"
    assert book.check("not-a-token") is None
    assert book.check("") is None
    now[0] += 61
    assert book.check(t) is None
    t2 = book.issue("me")
    book.revoke(t2)
    assert book.check(t2) is None
    t3 = book.issue("me")
    book.revoke_all()
    assert book.check(t3) is None


def test_token_book_keeps_a_bounded_number():
    book = TokenBook(ttl=600, limit=3)
    tokens = [book.issue("me") for _ in range(5)]
    assert [book.check(t) for t in tokens] == [None, None, "me", "me", "me"]


def test_throttle_blocks_one_address_after_repeated_failures():
    now = [0.0]
    th = LoginThrottle(per_address=3, overall=100, window=600, clock=lambda: now[0])
    for _ in range(3):
        assert th.retry_after("10.0.0.2") == 0
        th.failed("10.0.0.2")
    assert th.retry_after("10.0.0.2") > 0
    assert th.retry_after("10.0.0.3") == 0              # other addresses can still try
    now[0] += 601
    assert th.retry_after("10.0.0.2") == 0


def test_throttle_success_clears_that_address():
    th = LoginThrottle(per_address=3, overall=100, window=600)
    th.failed("10.0.0.2")
    th.failed("10.0.0.2")
    th.succeeded("10.0.0.2")
    th.failed("10.0.0.2")
    th.failed("10.0.0.2")
    assert th.retry_after("10.0.0.2") == 0


def test_throttle_overall_limit_across_addresses():
    th = LoginThrottle(per_address=100, overall=4, window=600)
    for i in range(4):
        th.failed(f"10.0.0.{i}")
    assert th.retry_after("10.0.0.99") > 0
