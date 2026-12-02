# Load test results

Test: `k6 run loadtest/transfers.js`. 20 virtual users, 30 seconds, random transfers
between 20 accounts. Local Mac, one uvicorn process, Postgres 16 in Docker.
All numbers are from my own runs.

| Run | Transfers/s | avg | p95 | p99 | Failures |
|---|---|---|---|---|---|
| Baseline (no changes) | 702 | 28.2ms | 47ms | 77.9ms | 0 of 21,188 |

Ledger reconciliation after the run: consistent.