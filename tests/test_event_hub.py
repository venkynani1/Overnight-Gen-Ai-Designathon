"""The shared event poller: many open streams cost one grouped query per interval, and only streams whose
session changed are woken."""
import asyncio

from conftest import launch
from forgeiq import event_hub
from forgeiq.db import session_scope
from forgeiq.events import emit


def test_one_query_wakes_only_the_changed_session(admin):
    _, [(_, s1), (_, s2)] = launch(admin, n=2)

    async def scenario():
        hub = event_hub.hub()
        t1, w1 = hub.subscribe(s1)
        t2, w2 = hub.subscribe(s2)
        t3, w3 = hub.subscribe(s1)
        await asyncio.sleep(event_hub.INTERVAL * 2.5)      # first observation wakes everyone once
        for w in (w1, w2, w3):
            w.clear()
        q0 = hub.queries
        with session_scope() as db:
            emit(db, s1, "test.ping", {})
        await asyncio.sleep(event_hub.INTERVAL * 2.5)
        woke = (w1.is_set(), w2.is_set(), w3.is_set())
        polls = hub.queries - q0
        for sid, t in ((s1, t1), (s2, t2), (s1, t3)):
            hub.unsubscribe(sid, t)
        await asyncio.sleep(event_hub.INTERVAL * 1.5)
        return woke, polls, hub._task.done()

    woke, polls, stopped = asyncio.run(scenario())
    assert woke == (True, False, True)
    assert 1 <= polls <= 4          # one grouped query per interval for all three streams, not one per stream
    assert stopped                  # the poller exits when no stream is open
