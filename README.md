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

All tests run in CI against a real PostgreSQL (and Redis) on every push.

- **Concurrency:** 50 simultaneous transfers from an account that can only afford 33 of them. Exactly 33 succeed, 17 are rejected, and the balance never goes negative. I also removed the lock on purpose to confirm the test fails without it.
- **Idempotency:** 20 simultaneous requests with the same key create exactly one transfer.
- **Failure:** 200 transfers run while a background thread keeps terminating database connections, some mid-transaction. Workers retry with the same idempotency key. Afterwards there are exactly 200 transfers, the balances are exact, and the reconciliation check passes. (This simulates dropped connections, not a full database crash.)
- **Reconciliation:** the check passes on clean data and flags a deliberately corrupted balance.
- **Rate limiting:** blocking after the limit, separate counters per account, disabled when set to 0, and fail-open when Redis is down.

## Reconciliation

`python -m app.reconcile` audits the database: every account's cached balance must equal the sum of its ledger entries, every transfer must have exactly two entries that cancel out, and the whole ledger must sum to zero. It exits with an error if anything is off. It reported a consistent ledger after each load test run.

## Performance

Load test with k6 (`loadtest/transfers.js`): 20 concurrent users, 30 seconds, random transfers between 20 accounts. Local Mac, one uvicorn process, Postgres in Docker.

- Baseline: median of about 685 transfers/s, median p99 about 82ms, 0 failed requests.
- Identical runs varied by about 15%, so I compared configurations by medians over 3-4 runs.
- A connection pool of 20 was clearly worse than the default of 10 (about 16% lower throughput, 2-3x the p99). A pool of 5 was within noise of 10, so I kept 10.
- With `EXPLAIN ANALYZE`, a deep page (position 1,500) read 1,520 rows with offset pagination and 20 rows with keyset pagination.

Full tables and caveats: [loadtest/RESULTS.md](loadtest/RESULTS.md)

## Rate limiting

Optional, per sending account, using a Redis counter per minute. Set `RATE_LIMIT_PER_MIN` (and `REDIS_URL`) to enable it. It is **off by default and off in the live demo**. If Redis is unreachable it fails open, so a Redis outage can't stop payments.

## Known limitations

- Free-tier hosting: the demo sleeps when idle, and the database can pause after inactivity.
- A retried request (same idempotency key) still counts against the rate limit.
- Migrations are plain SQL files applied by hand, with no migration tool tracking them.
- No authentication: it's a simulation.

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

Python, FastAPI, PostgreSQL (psycopg, raw SQL for the critical queries), Redis, Docker, GitHub Actions, k6. Deployed on Render with a Neon database.