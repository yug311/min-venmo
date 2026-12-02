import hashlib

from psycopg.types.json import Jsonb

from app.db import pool

SYSTEM_ACCOUNT_ID = 1


class AccountNotFound(Exception):
    pass


class InsufficientFunds(Exception):
    pass


class IdempotencyConflict(Exception):
    """Same key was reused with a different request."""


def transfer(from_id: int, to_id: int, amount_cents: int, idempotency_key: str) -> dict:
    # A fingerprint of the request, so we can detect a key reused with different data.
    request_hash = hashlib.sha256(
        f"{from_id}:{to_id}:{amount_cents}".encode()
    ).hexdigest()

    # Everything inside this "with" is ONE database transaction.
    # It commits if we finish, and rolls back everything if an error is raised.
    with pool.connection() as conn:

        # 1. Idempotency: try to claim the key. The database's unique rule decides.
        #    If another request holds the same key right now, this line waits for it.
        claimed = conn.execute(
            "INSERT INTO idempotency_keys (key, request_hash) VALUES (%s, %s) "
            "ON CONFLICT (key) DO NOTHING RETURNING key",
            (idempotency_key, request_hash),
        ).fetchone()

        if claimed is None:
            # Key already used. Return the saved result instead of moving money again.
            saved_hash, saved_response = conn.execute(
                "SELECT request_hash, response FROM idempotency_keys WHERE key = %s",
                (idempotency_key,),
            ).fetchone()
            if saved_hash != request_hash:
                raise IdempotencyConflict()
            return saved_response

        # 2. Lock both accounts, lowest id first (prevents deadlocks).
        #    Anyone else touching these accounts waits until we commit.
        rows = conn.execute(
            "SELECT id, balance_cents, is_system FROM accounts "
            "WHERE id = ANY(%s) ORDER BY id FOR UPDATE",
            ([from_id, to_id],),
        ).fetchall()
        accounts = {r[0]: r for r in rows}
        if len(accounts) != 2:
            raise AccountNotFound()

        # 3. Check the balance. Safe, because the row is locked.
        #    (The SYSTEM account is allowed to go negative.)
        _, from_balance, from_is_system = accounts[from_id]
        if not from_is_system and from_balance < amount_cents:
            raise InsufficientFunds()

        # 4. Record the transfer.
        transfer_id = conn.execute(
            "INSERT INTO transfers (from_account_id, to_account_id, amount_cents, idempotency_key) "
            "VALUES (%s, %s, %s, %s) RETURNING id",
            (from_id, to_id, amount_cents, idempotency_key),
        ).fetchone()[0]

        # 5. Two ledger entries: money out (negative) and money in (positive).
        conn.execute(
            "INSERT INTO ledger_entries (transfer_id, account_id, amount_cents) "
            "VALUES (%s, %s, %s), (%s, %s, %s)",
            (transfer_id, from_id, -amount_cents, transfer_id, to_id, amount_cents),
        )

        # 6. Update the cached balances.
        conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - %s WHERE id = %s",
            (amount_cents, from_id),
        )
        conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + %s WHERE id = %s",
            (amount_cents, to_id),
        )

        # 7. Save the result on the key, so retries get the same answer.
        response = {
            "transfer_id": transfer_id,
            "from_account_id": from_id,
            "to_account_id": to_id,
            "amount_cents": amount_cents,
        }
        conn.execute(
            "UPDATE idempotency_keys SET response = %s WHERE key = %s",
            (Jsonb(response), idempotency_key),
        )
        return response