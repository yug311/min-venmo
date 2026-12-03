import random

import redis

from app import ratelimit


def fresh_account_id() -> int:
    # Random id, so counters left over from earlier runs can't interfere.
    return random.randint(10_000_000, 99_999_999)


def test_blocks_after_limit(monkeypatch):
    monkeypatch.setattr(ratelimit, "RATE_LIMIT_PER_MIN", 3)
    acc = fresh_account_id()
    assert [ratelimit.allow(acc) for _ in range(5)] == [True, True, True, False, False]


def test_limit_is_per_account(monkeypatch):
    monkeypatch.setattr(ratelimit, "RATE_LIMIT_PER_MIN", 1)
    a, b = fresh_account_id(), fresh_account_id()
    assert ratelimit.allow(a) is True
    assert ratelimit.allow(a) is False
    assert ratelimit.allow(b) is True  # b has its own counter


def test_disabled_when_limit_is_zero(monkeypatch):
    monkeypatch.setattr(ratelimit, "RATE_LIMIT_PER_MIN", 0)
    acc = fresh_account_id()
    assert all(ratelimit.allow(acc) for _ in range(100))


def test_fails_open_when_redis_is_down(monkeypatch):
    monkeypatch.setattr(ratelimit, "RATE_LIMIT_PER_MIN", 1)
    # Point at a port where nothing is listening.
    dead = redis.Redis(port=1, socket_timeout=0.2, socket_connect_timeout=0.2)
    monkeypatch.setattr(ratelimit, "_client", dead)
    acc = fresh_account_id()
    assert ratelimit.allow(acc) is True
    assert ratelimit.allow(acc) is True  # still allowed: no limit without Redis