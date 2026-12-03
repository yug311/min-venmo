import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg

from app.db import pool
from app.reconcile import reconcile
from app.transfers import SYSTEM_ACCOUNT_ID, transfer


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


def count_transfers(from_id: int) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM transfers WHERE from_account_id = %s", (from_id,)
        ).fetchone()[0]


def test_killed_connections_never_lose_or_duplicate_money():
    a = make_account("A")
    b = make_account("B")
    transfer(SYSTEM_ACCOUNT_ID, a, 100_000, str(uuid.uuid4()))  # A starts with $1000.00

    stop = threading.Event()
    kills = []

    def chaos():
        # Keep killing other database connections, mid-transaction if we get lucky.
        while not stop.is_set():
            try:
                with pool.connection() as conn:
                    rows = conn.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = current_database() AND pid <> pg_backend_pid()"
                    ).fetchall()
                    kills.append(len(rows))
            except psycopg.Error:
                pass
            stop.wait(0.02)

    def send_one(_):
        key = str(uuid.uuid4())  # one key per payment, reused on every retry
        for _attempt in range(100):
            try:
                return transfer(a, b, 100, key)  # $1.00
            except (psycopg.OperationalError, psycopg.InterfaceError):
                continue  # connection died: retry with the SAME key
        raise AssertionError("gave up after 100 retries")

    chaos_thread = threading.Thread(target=chaos)
    chaos_thread.start()
    try:
        with ThreadPoolExecutor(max_workers=20) as ex:
            results = list(ex.map(send_one, range(200)))
    finally:
        stop.set()
        chaos_thread.join()

    pool.check()

    assert sum(kills) > 0                       # chaos really did kill connections
    assert len({r["transfer_id"] for r in results}) == 200  # 200 distinct payments
    assert count_transfers(a) == 200            # none lost, none duplicated
    assert get_balance(a) == 80_000
    assert get_balance(b) == 20_000
    assert reconcile() == []                    # the books still balance