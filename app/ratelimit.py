import os
import time

import redis

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
# Max transfers per account per minute. 0 means the limiter is off.
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "0"))

# Short timeouts, so a slow or dead Redis can't hang payments.
_client = redis.Redis.from_url(
    REDIS_URL, socket_timeout=0.2, socket_connect_timeout=0.2
)


def allow(account_id: int) -> bool:
    """Return True if this account may make another transfer right now."""
    if RATE_LIMIT_PER_MIN <= 0:
        return True

    window = int(time.time() // 60)  # changes every minute
    key = f"rl:transfer:{account_id}:{window}"
    try:
        pipe = _client.pipeline()
        pipe.incr(key)         # add 1 (creates the key at 1 if new)
        pipe.expire(key, 120)  # old counters clean themselves up
        count, _ = pipe.execute()
    except redis.RedisError:
        return True  # Redis is down: allow the payment (fail open)
    return count <= RATE_LIMIT_PER_MIN