from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.db import pool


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