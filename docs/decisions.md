# Design decisions

Short records of the main choices, the alternatives, and what I measured.

## 1. Pessimistic row locking for transfers

**Decision:** Lock both accounts with `SELECT ... FOR UPDATE` before checking the balance.

**Why:** Two transfers from the same account can both read "enough money" at the same moment. Locking makes the second one wait, so its balance check sees the first one's result.

**Evidence:** With 50 simultaneous transfers from an account that can afford 33, exactly 33 succeed. With the lock removed, the same test fails: the balance went negative and only the database CHECK constraint stopped it.

**Alternatives not tried:** Optimistic locking (version numbers, retry on conflict) and serializable transactions with retry. I haven't benchmarked either. I chose locking because it's simpler and these transfers collide on hot accounts, where optimistic retries would be frequent.

## 2. Lock accounts in id order

**Decision:** Lock both rows in one query with `ORDER BY id`.

**Why:** If A->B and B->A lock in opposite orders, each can end up waiting for the other forever (deadlock). A fixed order makes that impossible.

## 3. Idempotency enforced by the database

**Decision:** Claim the key with `INSERT ... ON CONFLICT DO NOTHING` on a primary-keyed table, inside the same transaction as the transfer. The saved response is returned on retries. Reusing a key with different data returns 409.

**Why:** Checking "have I seen this key?" in application code has a race: two simultaneous requests can both see "no". The database's unique constraint decides, and the second request waits for the first to commit.

**Evidence:** 20 simultaneous requests with one key create exactly one transfer.

## 4. Integer cents, double-entry ledger

**Decision:** Money is a BIGINT number of cents. Each transfer writes two append-only ledger entries that sum to zero. The account balance is a cached total.

**Why:** Floats cause rounding errors. An append-only ledger gives an audit trail, and a reconciliation check (`python -m app.reconcile`) can verify every cached balance against it.

## 5. Keyset pagination for history

**Decision:** Pages are requested with `before_id`, not an offset.

**Evidence:** On a deep page (position 1,500) of an account with about 2,000 entries, offset read 1,520 rows (0.267 ms) and keyset read 20 rows (0.059 ms). Both are fast at this size. The point is that keyset work stays constant while offset work grows with page depth.

## 6. Connection pool size: keep the default of 10

**Decision:** Max pool size stays at 10 (configurable with `POOL_MAX_SIZE`).

**Evidence:** Under load (20 users, 20 accounts), pool 20 was clearly worse than 10 (about 574 vs 685 transfers/s median, 2-3x the p99). Pool 5 was within the run-to-run noise of about 15%, so I couldn't show it was better.

**Likely reason (not measured):** with a larger pool, more transactions queue on the same row locks inside Postgres.

## 7. Rate limiter fails open

**Decision:** If Redis is unreachable, requests are allowed. The limiter is off by default.

**Why:** Rate limiting protects the API, but a Redis outage shouldn't stop payments. The tradeoff is that during an outage there is no limit. This is tested.

## 8. Postgres, hosted on Neon

**Decision:** The app runs on Render and the database on Neon.

**Why:** Render's free Postgres expires after 30 days, and Neon's free plan has no expiry. Postgres itself was chosen over SQLite for row-level locking.