import os

from psycopg_pool import ConnectionPool

# Read from an environment variable, with a local default for development.
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://venmo:venmo@localhost:5432/venmo"
)

POOL_MAX_SIZE = int(os.getenv("POOL_MAX_SIZE", "10"))

# open=False means we start it manually when the app starts.
pool = ConnectionPool(
    DATABASE_URL,
    min_size=1,
    max_size=POOL_MAX_SIZE,
    open=False,
    # Test a connection before handing it out, and replace it if it died.
    check=ConnectionPool.check_connection,
    # Don't use server-side prepared statements, so it also works if the
    # connection string goes through a connection pooler (PgBouncer).
    kwargs={"prepare_threshold": None},
)