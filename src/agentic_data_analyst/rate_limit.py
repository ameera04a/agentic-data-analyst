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


# Test all independent windows before charging any of them.
reserve = redis_client.register_script("""
for i,key in ipairs(KEYS) do
  if tonumber(redis.call('GET',key) or '0') >= tonumber(ARGV[i]) then
    return {i, redis.call('TTL',key)}
  end
end
for i,key in ipairs(KEYS) do
  if redis.call('INCR',key) == 1 then redis.call('EXPIRE',key,86400) end
end
return {0,0}
""")


def reserve_guest(keys, limits, reasons):
    index, ttl = reserve(keys=keys, args=limits)
    if index:
        raise HTTPException(
            429, reasons[index - 1], headers={"Retry-After": str(max(1, ttl))}
        )


def limit_guest_session(peer):
    reserve_guest(
        [f"guest:sessions:{peer}"],
        [settings.guest_sessions_per_ip],
        ["Guest session limit reached for this network."],
    )


def charge_guest(user_id, peer):
    reserve_guest(
        [f"guest:daily:{user_id}", f"guest:submit:{peer}", "guest:budget"],
        [
            settings.guest_daily_limit,
            settings.guest_submissions_per_ip,
            settings.guest_global_budget,
        ],
        [
            "Guest quota exhausted.",
            "Guest submission limit reached for this network.",
            "Daily guest inference budget exhausted.",
        ],
    )


def guest_remaining(user_id):
    return max(
        0,
        settings.guest_daily_limit
        - int(redis_client.get(f"guest:daily:{user_id}") or 0),
    )
