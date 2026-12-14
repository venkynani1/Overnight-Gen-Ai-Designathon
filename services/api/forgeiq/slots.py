"""Admission control for paid, bursty work: sandbox runs and AI generations.

600 students pressing Run in the last minutes would otherwise start hundreds of microVMs and AI streams at once, past
provider rate limits and cost plans. Each job takes a slot before it starts and gives it back when it ends; when every
slot is taken the job waits its turn (FIFO by arrival, polling every second) instead of failing. Waiting costs almost
nothing on Fluid compute, which bills active CPU.

Backends (same behaviour):
* Upstash Redis over its REST API, when UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN are set (added by the Vercel
  Marketplace integration). A sorted set per kind holds the holders, scored by expiry.
* Postgres otherwise: rows in work_slots under a transaction-scoped advisory lock per kind.
Slots expire on their own (lease), so a crashed instance never leaks capacity.
"""
from __future__ import annotations

import contextlib
import hashlib
import secrets
import time

import httpx
from sqlalchemy import text

from .config import get_settings
from .db import session_scope

LEASE_S = 330          # longer than any job's own timeout (sandbox 300 s)


class Busy(Exception):
    """No slot became free within the wait limit."""


def _cap(kind: str) -> int:
    st = get_settings()
    return {"sandbox": st.max_concurrent_sandboxes, "ai": st.max_concurrent_ai}.get(kind, 50)


# --------------------------------------------------------------------------------------------------- Upstash Redis
def _redis(cmds: list[list]) -> list:
    st = get_settings()
    r = httpx.post(st.upstash_redis_rest_url.rstrip("/") + "/multi-exec", json=cmds,
                   headers={"Authorization": f"Bearer {st.upstash_redis_rest_token}"}, timeout=5)
    r.raise_for_status()
    return [x.get("result") for x in r.json()]


_TRY = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
if redis.call('ZCARD', KEYS[1]) < tonumber(ARGV[3]) then
  redis.call('ZADD', KEYS[1], ARGV[2], ARGV[4])
  return 1
end
return 0
"""


def _redis_try(kind: str, holder: str) -> bool:
    now = time.time()
    res = _redis([["EVAL", _TRY, 1, f"hexaiq:slots:{kind}", str(now), str(now + LEASE_S), str(_cap(kind)), holder]])
    return res[0] == 1


def _redis_release(kind: str, holder: str) -> None:
    _redis([["ZREM", f"hexaiq:slots:{kind}", holder]])


# ---------------------------------------------------------------------------------------------------- Postgres
def _pg_try(kind: str, holder: str) -> bool:
    lock = int(hashlib.sha256(f"slots:{kind}".encode()).hexdigest()[:15], 16)
    with session_scope() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock})
        db.execute(text("DELETE FROM work_slots WHERE kind = :k AND expires_at < now()"), {"k": kind})
        n = db.execute(text("SELECT count(*) FROM work_slots WHERE kind = :k"), {"k": kind}).scalar()
        if n >= _cap(kind):
            db.commit()
            return False
        db.execute(text("INSERT INTO work_slots (holder, kind, expires_at) VALUES (:h, :k, now() + make_interval(secs => :s))"),
                   {"h": holder, "k": kind, "s": LEASE_S})
        db.commit()
        return True


def _pg_release(kind: str, holder: str) -> None:
    with session_scope() as db:
        db.execute(text("DELETE FROM work_slots WHERE holder = :h"), {"h": holder})
        db.commit()


def _use_redis() -> bool:
    st = get_settings()
    return bool(st.upstash_redis_rest_url and st.upstash_redis_rest_token)


@contextlib.contextmanager
def slot(kind: str, wait_s: float = 120.0, on_wait=None):
    """Hold one slot of `kind` for the duration of the block. Raises Busy after wait_s without a slot."""
    holder = f"{kind}:{secrets.token_hex(8)}"
    redis = _use_redis()
    take, give = (_redis_try, _redis_release) if redis else (_pg_try, _pg_release)
    deadline, told = time.monotonic() + wait_s, False
    while True:
        try:
            if take(kind, holder):
                break
        except Exception:
            if redis:   # Redis unreachable: fall back to Postgres rather than stop the exam
                redis, take, give = False, _pg_try, _pg_release
                continue
            raise
        if not told and on_wait:
            on_wait()
            told = True
        if time.monotonic() > deadline:
            raise Busy(kind)
        time.sleep(1.0)
    try:
        yield
    finally:
        try:
            give(kind, holder)
        except Exception:
            pass   # the lease expires on its own


def usage() -> dict:
    """Slots in use per kind (status page and the load test)."""
    out = {}
    for kind in ("sandbox", "ai"):
        try:
            if _use_redis():
                now = time.time()
                res = _redis([["ZREMRANGEBYSCORE", f"hexaiq:slots:{kind}", "-inf", str(now)], ["ZCARD", f"hexaiq:slots:{kind}"]])
                n = res[1]
            else:
                with session_scope() as db:
                    n = db.execute(text("SELECT count(*) FROM work_slots WHERE kind = :k AND expires_at > now()"), {"k": kind}).scalar()
            out[kind] = {"in_use": int(n), "cap": _cap(kind), "backend": "redis" if _use_redis() else "postgres"}
        except Exception as e:
            out[kind] = {"error": type(e).__name__}
    return out
