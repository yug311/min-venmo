# Mini Venmo: Design Doc

## 1. Goal and scope

**What it is:** A simulated payments backend where users hold balances, deposit money, and send money to each other. No real money is involved.

**In scope:**
- Create accounts
- Deposit (simulated)
- Transfer money between accounts, safe under concurrent requests
- View balance and paginated transaction history

**Out of scope (on purpose):**
- Real money, banks, or card payments
- Login/authentication
- Multiple currencies
- Mobile app

## 2. Tech stack

- Python + FastAPI
- PostgreSQL 16 (Docker), accessed with psycopg + connection pool
- Raw SQL for critical queries (locking, ledger)
- Docker Compose for local dev
- GitHub Actions for CI

## 3. Data model

All money is stored as **integer cents**, never floats.

- **accounts**: id, owner_name, balance_cents, created_at
- **transfers**: id, from_account_id, to_account_id, amount_cents (must be > 0), idempotency_key, created_at
- **ledger_entries**: id, transfer_id, account_id, amount_cents (negative = debit, positive = credit), created_at
- **idempotency_keys**: key (primary key), request_hash, response (JSON), created_at

Rules:
- The ledger is **append-only**: rows are never updated or deleted.
- Every transfer writes two ledger entries that sum to zero.
- `accounts.balance_cents` is a cached total. It must always equal the sum of that account's ledger entries.
- A special system account represents "the outside world". A deposit is a transfer from it. Its balance may go negative.

## 4. API

- `POST /accounts`: create an account
- `POST /deposit`: add money to an account
- `POST /transfers`: send money (requires an `Idempotency-Key` header)
- `GET /accounts/{id}`: get balance
- `GET /accounts/{id}/transactions`: paginated history (keyset pagination)
- `GET /health`: health check

## 5. Transfer flow (the core)

Runs inside ONE database transaction:

1. Check the idempotency key: `INSERT ... ON CONFLICT DO NOTHING`. If it already existed, return the original result.
2. Lock both accounts: `SELECT ... WHERE id = ANY(...) ORDER BY id FOR UPDATE`.
3. Check the sender has enough balance. If not, fail with InsufficientFunds.
4. Insert the transfer row.
5. Insert two ledger entries (debit and credit).
6. Update both balances.
7. Save the response on the idempotency key and commit.

If anything fails, the whole transaction rolls back and nothing changes.

## 6. Key decisions

**Pessimistic locking (`FOR UPDATE`) over optimistic locking.**
Transfers on the same account are likely to collide, and a lock is simple and correct. Optimistic locking would force retries on conflict. I may benchmark both later.

**Lock accounts in ID order.**
If A->B and B->A run at the same time and lock in different orders, they deadlock. A fixed order (lowest ID first) makes that impossible.

**Idempotency enforced by the database.**
A unique constraint on the key is the final referee. Application code alone can't stop two simultaneous duplicate requests. Same key with a different request body returns an error.

**Integer cents.**
Floats cause rounding errors. Integers are exact.

**Postgres, not SQLite.**
SQLite has no row-level locking and locks the whole database on writes.

**Keyset pagination, not offset.**
Offset gets slower as the page number grows. Keyset stays fast.

## 7. Testing plan

- Unit tests for validation and business rules
- Integration tests against real Postgres (not SQLite)
- Concurrency test: ~50 simultaneous transfers, then assert no balance went negative and total money is unchanged
- Idempotency test: same key sent many times at once creates exactly one transfer
- Ledger check: every account's balance equals the sum of its ledger entries

## 8. Later (stretch)

- Failure test: kill the database mid-transfer and verify no money is lost or duplicated
- Load test with k6 or Locust, plus EXPLAIN and index tuning
- Nightly reconciliation job
- Pending/settled/failed transfer states
- Redis rate limiting