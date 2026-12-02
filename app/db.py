import os

from psycopg_pool import ConnectionPool

# Read from an environment variable, with a local default for development.
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://venmo:venmo@localhost:5432/venmo"
)

# open=False means we start it manually when the app starts.
pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, open=False)