"""Admission control: a capped number of concurrent sandbox runs; further jobs wait, then get a slot as one frees."""
import threading
import time

import pytest
from forgeiq import slots
from forgeiq.config import get_settings
from forgeiq.db import session_scope
from sqlalchemy import text


@pytest.fixture
def cap2(monkeypatch):
    monkeypatch.setattr(get_settings(), "max_concurrent_sandboxes", 2)
    monkeypatch.setattr(get_settings(), "upstash_redis_rest_url", "")
    with session_scope() as db:
        db.execute(text("DELETE FROM work_slots"))
        db.commit()


def test_cap_waits_then_admits(cap2):
    with slots.slot("sandbox"), slots.slot("sandbox"):
        assert slots.usage()["sandbox"]["in_use"] == 2
        with pytest.raises(slots.Busy):
            with slots.slot("sandbox", wait_s=1.5):
                pass
    assert slots.usage()["sandbox"]["in_use"] == 0

    order, waited = [], []
    first = threading.Event()

    def hold():
        with slots.slot("sandbox"):
            first.set()
            time.sleep(1.5)
            order.append("holder done")

    t1, t2 = threading.Thread(target=hold), threading.Thread(target=hold)
    t1.start(), t2.start()
    first.wait(5)
    time.sleep(0.3)
    t0 = time.monotonic()
    with slots.slot("sandbox", wait_s=10, on_wait=lambda: waited.append(True)):
        order.append("third admitted")
        assert time.monotonic() - t0 >= 0.5        # it had to wait for a slot
    t1.join(), t2.join()
    assert waited == [True] and order.index("third admitted") >= 1


def test_expired_lease_frees_capacity(cap2):
    with session_scope() as db:
        db.execute(text("INSERT INTO work_slots (holder, kind, expires_at) VALUES ('dead-1', 'sandbox', now() - interval '1 minute'), "
                        "('dead-2', 'sandbox', now() - interval '1 minute')"))
        db.commit()
    with slots.slot("sandbox", wait_s=2):   # crashed holders never leak capacity
        assert slots.usage()["sandbox"]["in_use"] == 1
