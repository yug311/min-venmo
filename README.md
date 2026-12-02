![CI](https://github.com/yug311/min-venmo/actions/workflows/ci.yml/badge.svg)

# Mini Venmo

A simulated payments backend: users hold balances, deposit money, and send money to each other. **No real money is involved.** The focus is correctness under concurrency.

**Live demo:** https://min-venmo.onrender.com/docs

> The demo runs on a free host that sleeps after 15 minutes of no traffic. The first request can take about a minute to wake it up.

## What it does

- Create accounts, deposit (simulated), transfer money, view balance and paginated history
- Transfers are safe under concurrent requests: no overdrafts, no double-charges on retries

## How it works

- **Double-entry ledger.** Every transfer writes two append-only ledger entries (a debit and a credit) that sum to zero. The balance on each account is a cached total that must match its ledger.
- **Row-level locking.** A transfer locks both accounts with `SELECT ... FOR UPDATE`, always lowest id first, so two simultaneous transfers can't overdraw an account or deadlock.
- **Idempotency keys.** Clients send an `Idempotency-Key` header. A database unique constraint decides who wins, so retries and simultaneous duplicates return the original result instead of moving money twice.
- **Integer cents.** Money is never stored as a float.
- **Keyset pagination** for transaction history, so deep pages stay fast.

More detail and the reasoning behind each choice: [DESIGN.md](DESIGN.md)

## Try it

Set the URL, then create two accounts (note the `id` each one returns):

```bash
URL=https://min-venmo.onrender.com

curl -X POST $URL/accounts -H "Content-Type: application/json" -d '{"owner_name": "Alice"}'
curl -X POST $URL/accounts -H "Content-Type: application/json" -d '{"owner_name": "Bob"}'
```

Deposit $10.00 into Alice's account (replace `ALICE_ID`):

```bash
curl -X POST $URL/deposit -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"account_id": ALICE_ID, "amount_cents": 1000}'
```

Send $3.00 from Alice to Bob (replace both ids):

```bash
curl -X POST $URL/transfers -H "Content-Type: application/json" \
  -H "Idempotency-Key: $(uuidgen)" \
  -d '{"from_account_id": ALICE_ID, "to_account_id": BOB_ID, "amount_cents": 300}'
```

Check balances and history:

```bash
curl $URL/accounts/ALICE_ID
curl "$URL/accounts/ALICE_ID/transactions?limit=10"
```

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| POST | `/accounts` | Create an account |
| POST | `/deposit` | Add money (needs `Idempotency-Key`) |
| POST | `/transfers` | Send money (needs `Idempotency-Key`) |
| GET | `/accounts/{id}` | Get balance |
| GET | `/accounts/{id}/transactions` | Paginated history (`limit`, `before_id`) |
| GET | `/health` | Health check |

## Tests

- **Concurrency:** 50 simultaneous transfers from an account that can only afford 33 of them. Exactly 33 succeed, 17 are rejected, and the balance never goes negative.
- **Idempotency:** 20 simultaneous requests with the same key create exactly one transfer.
- I also removed the lock on purpose to confirm the concurrency test fails without it.
- CI runs all tests against a real PostgreSQL on every push.

## Run locally

Requires Docker and Python 3.

```bash
docker compose up -d
docker compose exec -T db psql -U venmo -d venmo < migrations/001_init.sql
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
fastapi dev app/main.py
```

Then open http://127.0.0.1:8000/docs. Run the tests with `python -m pytest -v`.

## Tech

Python, FastAPI, PostgreSQL (psycopg, raw SQL for the critical queries), Docker, GitHub Actions. Deployed on Render with a Neon database.