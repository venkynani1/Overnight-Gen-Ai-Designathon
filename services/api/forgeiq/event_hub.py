"""One database poller per process for every open event stream.

Before: each SSE connection polled session_events every 0.4 s and kept its request's DB session (and so a
pooled connection) open for the whole stream. 600 candidates meant ~1,500 queries/s and 600 pinned
connections; the 600-user load test failed at ~340 streams with "too many clients".

Now: a stream releases its DB session after authorisation and waits on an asyncio.Event. One hub task per
event loop runs a single grouped query every INTERVAL seconds for all watched sessions and wakes only the
streams whose session has a new event; those streams then read their new rows with a short-lived session.
"""
from __future__ import annotations

import asyncio
import logging
import weakref

from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from . import models as m
from .db import session_scope

log = logging.getLogger("forgeiq.events")
INTERVAL = 0.5
BATCH = 500


class EventHub:
    def __init__(self) -> None:
        self._watch: dict[str, dict[int, asyncio.Event]] = {}
        self._top: dict[str, int] = {}
        self._task: asyncio.Task | None = None
        self._n = 0
        self.queries = 0

    def subscribe(self, sid: str) -> tuple[int, asyncio.Event]:
        self._n += 1
        ev = asyncio.Event()
        self._watch.setdefault(sid, {})[self._n] = ev
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._run())
        return self._n, ev

    def unsubscribe(self, sid: str, token: int) -> None:
        subs = self._watch.get(sid)
        if subs is None:
            return
        subs.pop(token, None)
        if not subs:
            self._watch.pop(sid, None)
            self._top.pop(sid, None)

    @staticmethod
    def _tops(sids: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        with session_scope() as db:
            for i in range(0, len(sids), BATCH):
                part = sids[i:i + BATCH]
                out.update(db.execute(select(m.SessionEvent.session_id, func.max(m.SessionEvent.seq))
                                      .where(m.SessionEvent.session_id.in_(part))
                                      .group_by(m.SessionEvent.session_id)).all())
        return out

    async def _run(self) -> None:
        while self._watch:
            sids = list(self._watch)
            try:
                tops = await run_in_threadpool(self._tops, sids)
                self.queries += 1
            except Exception:  # a failed poll only delays delivery; streams also re-read on their own timeout
                log.exception("event hub poll failed")
                tops = {}
            for sid, top in tops.items():
                if self._top.get(sid) != top:
                    self._top[sid] = top
                    for ev in list(self._watch.get(sid, {}).values()):
                        ev.set()
            await asyncio.sleep(INTERVAL)


_hubs: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, EventHub]" = weakref.WeakKeyDictionary()


def hub() -> EventHub:
    loop = asyncio.get_running_loop()
    h = _hubs.get(loop)
    if h is None:
        h = _hubs[loop] = EventHub()
    return h
