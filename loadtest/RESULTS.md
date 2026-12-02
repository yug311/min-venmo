# Load test results

Test: `k6 run loadtest/transfers.js`. 20 virtual users, 30 seconds, random transfers
between 20 accounts. Local Mac, one uvicorn process, Postgres 16 in Docker.
All numbers are from my own runs.

| Run | Transfers/s | avg | p95 | p99 | Failures |
|---|---|---|---|---|---|
| Baseline (no changes) | 702 | 28.2ms | 47ms | 77.9ms | 0 of 21,188 |

Ledger reconciliation after the run: consistent.



## History query (EXPLAIN ANALYZE)

Table: about 42,000 ledger rows. Account 37 has about 2,000 entries.

- Index `idx_ledger_account_id` is used for a quiet account (Postgres picks the primary key
  scan for an account with many recent rows). Both plans run in under 0.2 ms, so no change was needed.
- Deep page (position 1,500), selecting only `id`:

| Pagination | Rows read | Execution time |
|---|---|---|
| Offset (`OFFSET 1500 LIMIT 20`) | 1,520 | 0.267 ms |
| Keyset (`id < X LIMIT 20`) | 20 | 0.059 ms |

Offset work grows with page depth; keyset work stays constant.