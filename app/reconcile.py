import sys

from app.db import pool


def reconcile() -> list[str]:
    """Return a list of problems. An empty list means the books are consistent."""
    problems = []
    with pool.connection() as conn:
        # 1. Every account's cached balance must equal the sum of its ledger entries.
        rows = conn.execute(
            "SELECT a.id, a.balance_cents, COALESCE(SUM(l.amount_cents), 0) "
            "FROM accounts a LEFT JOIN ledger_entries l ON l.account_id = a.id "
            "GROUP BY a.id, a.balance_cents "
            "HAVING a.balance_cents <> COALESCE(SUM(l.amount_cents), 0)"
        ).fetchall()
        for account_id, cached, ledger in rows:
            problems.append(
                f"Account {account_id}: cached balance {cached} but ledger says {ledger}"
            )

        # 2. Every transfer must have exactly two ledger entries that sum to zero.
        rows = conn.execute(
            "SELECT t.id FROM transfers t "
            "LEFT JOIN ledger_entries l ON l.transfer_id = t.id "
            "GROUP BY t.id "
            "HAVING COUNT(l.id) <> 2 OR COALESCE(SUM(l.amount_cents), 0) <> 0"
        ).fetchall()
        for (transfer_id,) in rows:
            problems.append(f"Transfer {transfer_id}: ledger entries are missing or unbalanced")

        # 3. Across the whole system, money in and money out must cancel to zero.
        total = conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM ledger_entries"
        ).fetchone()[0]
        if total != 0:
            problems.append(f"Ledger total is {total}, expected 0")

    return problems


if __name__ == "__main__":
    pool.open()
    found = reconcile()
    pool.close()
    if found:
        print("PROBLEMS FOUND:")
        for p in found:
            print(" -", p)
        sys.exit(1)
    print("OK: ledger is consistent")