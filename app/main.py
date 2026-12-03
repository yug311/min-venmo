from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from app.ratelimit import allow
from app.db import pool
from app.transfers import (
    SYSTEM_ACCOUNT_ID,
    AccountNotFound,
    IdempotencyConflict,
    InsufficientFunds,
    transfer,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open()   # runs when the app starts
    yield
    pool.close()  # runs when the app stops


app = FastAPI(title="Mini Venmo", lifespan=lifespan)


@app.get("/health")
def health():
    # Proves the app can actually reach the database.
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}

class AccountCreate(BaseModel):
    owner_name: str = Field(min_length=1, max_length=100)


@app.post("/accounts", status_code=201)
def create_account(body: AccountCreate):
    with pool.connection() as conn:
        row = conn.execute(
            "INSERT INTO accounts (owner_name) VALUES (%s) "
            "RETURNING id, owner_name, balance_cents",
            (body.owner_name,),
        ).fetchone()
    return {"id": row[0], "owner_name": row[1], "balance_cents": row[2]}


@app.get("/accounts/{account_id}")
def get_account(account_id: int):
    with pool.connection() as conn:
        row = conn.execute(
            "SELECT id, owner_name, balance_cents FROM accounts "
            "WHERE id = %s AND NOT is_system",
            (account_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return {"id": row[0], "owner_name": row[1], "balance_cents": row[2]}


IdempotencyKey = Annotated[str, Header(min_length=1, max_length=200)]


class DepositRequest(BaseModel):
    account_id: int
    amount_cents: int = Field(gt=0)


class TransferRequest(BaseModel):
    from_account_id: int
    to_account_id: int
    amount_cents: int = Field(gt=0)


def run_transfer(from_id: int, to_id: int, amount_cents: int, key: str):
    try:
        return transfer(from_id, to_id, amount_cents, key)
    except AccountNotFound:
        raise HTTPException(status_code=404, detail="Account not found")
    except InsufficientFunds:
        raise HTTPException(status_code=422, detail="Insufficient funds")
    except IdempotencyConflict:
        raise HTTPException(
            status_code=409, detail="Idempotency-Key was already used for a different request"
        )


@app.post("/deposit", status_code=201)
def deposit(body: DepositRequest, idempotency_key: IdempotencyKey):
    if body.account_id == SYSTEM_ACCOUNT_ID:
        raise HTTPException(status_code=404, detail="Account not found")
    return run_transfer(SYSTEM_ACCOUNT_ID, body.account_id, body.amount_cents, idempotency_key)


@app.post("/transfers", status_code=201)
def create_transfer(body: TransferRequest, idempotency_key: IdempotencyKey):
    # Block the SYSTEM account here.
    if SYSTEM_ACCOUNT_ID in (body.from_account_id, body.to_account_id):
        raise HTTPException(status_code=404, detail="Account not found")

    if body.from_account_id == body.to_account_id:
        raise HTTPException(status_code=400, detail="Cannot transfer to the same account")

    # Check rate limit for the sending account.
    if not allow(body.from_account_id):
        raise HTTPException(
            status_code=429,
            detail="Too many transfer requests. Try again later."
        )

    return run_transfer(
        body.from_account_id, body.to_account_id, body.amount_cents, idempotency_key
    )


@app.get("/accounts/{account_id}/transactions")
def list_transactions(
    account_id: int,
    limit: int = Query(20, ge=1, le=100),
    before_id: int | None = None,
):
    with pool.connection() as conn:
        exists = conn.execute(
            "SELECT 1 FROM accounts WHERE id = %s AND NOT is_system",
            (account_id,),
        ).fetchone()
        if exists is None:
            raise HTTPException(status_code=404, detail="Account not found")

        # Ask for one extra row, so we know whether there is a next page.
        rows = conn.execute(
            "SELECT id, transfer_id, amount_cents, created_at FROM ledger_entries "
            "WHERE account_id = %s AND (%s::bigint IS NULL OR id < %s) "
            "ORDER BY id DESC LIMIT %s",
            (account_id, before_id, before_id, limit + 1),
        ).fetchall()

    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "items": [
            {
                "id": r[0],
                "transfer_id": r[1],
                "amount_cents": r[2],
                "created_at": r[3],
            }
            for r in rows
        ],
        "next_before_id": rows[-1][0] if has_more else None,
    }