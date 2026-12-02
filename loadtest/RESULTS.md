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




## Connection pool size

Same test, only `POOL_MAX_SIZE` changed. Identical runs vary by about 15%, so I ran each
config 3-4 times and compare medians and ranges.

| Pool size | Transfers/s per run | Median | p99 per run |
|---|---|---|---|
| 5 | 776, 782, 671 | ~776 | 48, 43, 66ms |
| 10 (default) | 702, 799, 667, 652 | ~685 | 78, 48, 87, 90ms |
| 20 | 622, 533, 574 | ~574 | 154, 245, 178ms |

Findings:
- Pool 20 was clearly worse: about 16% lower throughput and 2-3x the p99 of the default.
- Pool 5 vs 10 is within run-to-run noise, so I kept the default of 10.
- Likely cause (not measured): with 20 users on 20 accounts, a larger pool lets more
  transactions pile up on the same row locks.
- Limits: one uvicorn process, Postgres in Docker on a Mac, runs were sequential.