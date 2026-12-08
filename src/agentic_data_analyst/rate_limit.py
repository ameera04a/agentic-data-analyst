from fastapi import HTTPException, Request
from redis import Redis

from agentic_data_analyst.config import settings

redis_client = Redis.from_url(
    settings.redis_url, socket_timeout=2, socket_connect_timeout=2
)

# Keep the increment and the first expiry atomic across API processes.
consume = redis_client.register_script("""
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
if count > tonumber(ARGV[2]) then return redis.call('TTL', KEYS[1]) end
return -1
""")


def enforce_rate(key: str, limit: int):
    ttl = consume(
        keys=[f"analyst:rate:{key}"], args=[settings.rate_window_seconds, limit]
    )
    if ttl >= 0:
        raise HTTPException(
            429, "Rate limit exceeded.", headers={"Retry-After": str(max(1, ttl))}
        )


def limit_auth(request: Request):
    peer = request.client.host if request.client else "unknown"
    enforce_rate(f"auth:{peer}", settings.auth_rate_limit)
