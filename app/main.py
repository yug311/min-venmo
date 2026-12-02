from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import pool

from pydantic import BaseModel, Field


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