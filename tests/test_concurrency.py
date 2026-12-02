import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import pool
from app.transfers import SYSTEM_ACCOUNT_ID, InsufficientFunds, transfer


@pytest.fixture(scope="module", autouse=True)
def open_pool():
    pool.open()
    yield
    pool.close()


def make_account(name: str) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "INSERT INTO accounts (owner_name) VALUES (%s) RETURNING id", (name,)
        ).fetchone()[0]


def get_balance(account_id: int) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = %s", (account_id,)
        ).fetchone()[0]


def ledger_sum(account_id: int) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM ledger_entries WHERE account_id = %s",
            (account_id,),
        ).fetchone()[0]


def test_concurrent_transfers_never_overdraw():
    a = make_account("A")
    b = make_account("B")
    transfer(SYSTEM_ACCOUNT_ID, a, 10_000, str(uuid.uuid4()))  # A starts with $100.00

    def attempt(_):
        try:
            transfer(a, b, 300, str(uuid.uuid4()))  # each tries to send $3.00
            return "ok"
        except InsufficientFunds:
            return "insufficient"

    # 50 transfers at the same time = $150 requested, but A only has $100.
    with ThreadPoolExecutor(max_workers=50) as ex:
        results = list(ex.map(attempt, range(50)))

    assert results.count("ok") == 33            # 33 x $3.00 = $99.00 fits
    assert results.count("insufficient") == 17  # the rest must be rejected
    assert get_balance(a) == 100                # $1.00 left, never negative
    assert get_balance(b) == 9_900
    assert ledger_sum(a) == get_balance(a)      # ledger matches cached balance
    assert ledger_sum(b) == get_balance(b)


def count_transfers_with_key(key: str) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM transfers WHERE idempotency_key = %s", (key,)
        ).fetchone()[0]


def test_same_idempotency_key_sent_at_once_moves_money_once():
    a = make_account("A")
    b = make_account("B")
    transfer(SYSTEM_ACCOUNT_ID, a, 10_000, str(uuid.uuid4()))  # A starts with $100.00

    key = str(uuid.uuid4())  # ONE key, shared by every request

    def attempt(_):
        return transfer(a, b, 300, key)

    # 20 identical requests (same key, same data) at the same moment.
    with ThreadPoolExecutor(max_workers=20) as ex:
        results = list(ex.map(attempt, range(20)))

    assert all(r == results[0] for r in results)  # everyone got the same answer
    assert count_transfers_with_key(key) == 1     # only one transfer was created
    assert get_balance(a) == 9_700                # only $3.00 left A, not $60.00
    assert get_balance(b) == 300