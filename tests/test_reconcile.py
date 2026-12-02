import uuid

from app.db import pool
from app.reconcile import reconcile
from app.transfers import SYSTEM_ACCOUNT_ID, transfer


def make_account(name: str) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "INSERT INTO accounts (owner_name) VALUES (%s) RETURNING id", (name,)
        ).fetchone()[0]


def test_reconcile_is_clean_after_normal_transfers():
    a = make_account("A")
    b = make_account("B")
    transfer(SYSTEM_ACCOUNT_ID, a, 1_000, str(uuid.uuid4()))
    transfer(a, b, 250, str(uuid.uuid4()))
    assert reconcile() == []


def test_reconcile_detects_a_corrupted_balance():
    a = make_account("A")
    transfer(SYSTEM_ACCOUNT_ID, a, 1_000, str(uuid.uuid4()))

    # Corrupt the cached balance, like a bug or a bad manual edit would.
    with pool.connection() as conn:
        conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + 100 WHERE id = %s", (a,)
        )
    try:
        problems = reconcile()
        assert any(f"Account {a}:" in p for p in problems)
    finally:
        # Always repair it, so other tests see a clean database.
        with pool.connection() as conn:
            conn.execute(
                "UPDATE accounts SET balance_cents = balance_cents - 100 WHERE id = %s", (a,)
            )