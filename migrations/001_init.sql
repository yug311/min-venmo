CREATE TABLE accounts (
    id            BIGSERIAL PRIMARY KEY,
    owner_name    TEXT NOT NULL,
    balance_cents BIGINT NOT NULL DEFAULT 0,
    is_system     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Normal accounts can never go negative. The system account can.
    CONSTRAINT balance_not_negative CHECK (is_system OR balance_cents >= 0)
);

CREATE TABLE transfers (
    id              BIGSERIAL PRIMARY KEY,
    from_account_id BIGINT NOT NULL REFERENCES accounts(id),
    to_account_id   BIGINT NOT NULL REFERENCES accounts(id),
    amount_cents    BIGINT NOT NULL CHECK (amount_cents > 0),
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT different_accounts CHECK (from_account_id <> to_account_id)
);

CREATE TABLE ledger_entries (
    id           BIGSERIAL PRIMARY KEY,
    transfer_id  BIGINT NOT NULL REFERENCES transfers(id),
    account_id   BIGINT NOT NULL REFERENCES accounts(id),
    amount_cents BIGINT NOT NULL CHECK (amount_cents <> 0), -- negative = debit, positive = credit
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Makes "history for one account, newest first" fast (used for keyset pagination).
CREATE INDEX idx_ledger_account_id ON ledger_entries (account_id, id DESC);

CREATE TABLE idempotency_keys (
    key          TEXT PRIMARY KEY,
    request_hash TEXT NOT NULL,
    response     JSONB, -- empty until the transfer finishes
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The "outside world" account. Deposits are transfers from this account.
INSERT INTO accounts (owner_name, is_system) VALUES ('SYSTEM', TRUE);