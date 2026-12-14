"""Locust load test: N concurrent candidates in one exam, at realistic per-student rates.

Each virtual student joins with an invitation token, starts the attempt, keeps the live event stream (SSE) open for
the whole test, and then works: a monitoring heartbeat every 20 s, a 320-px JPEG proctoring still every 60 s, a focus/blur signal every 2 min, an AI
prompt every 4 min and a public test run every 3 min (polled to completion), plus a page refresh every 5 min.

Prepare tokens first (tests/load/prepare.py writes tokens.json), then:
    locust -f tests/load/locustfile.py --headless -u 600 -r 10 -t 9m --host http://127.0.0.1:8100 --csv /tmp/lt
"""
import base64
import json
import os
import random
import time
import uuid

import gevent
from locust import HttpUser, between, events, task

TOKENS = json.load(open(os.environ.get("LT_TOKENS", "/tmp/lt_tokens.json")))
_next = iter(range(len(TOKENS)))
# A real 320x240 JPEG at quality 0.6 is 9-14 KB; this payload is the same size.
# LT_RUN_EVERY=0 leaves code execution out, to measure the API tier alone (production runs code on separate microVMs)
RUN_EVERY = int(os.environ.get("LT_RUN_EVERY", "180"))
# LT_PROMPTS=0 sends no AI prompts: against a live deployment each prompt is a paid model request
PROMPTS = os.environ.get("LT_PROMPTS", "1") != "0"
STILL = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + os.urandom(11_000)).decode()   # JPEG magic + 11 KB
PROMPT = ("Implement solve(payload) that reconciles payment events per merchant: sum captured amounts minus refunds, "
          "ignore events after the cutoff, return totals sorted by merchant id, and handle an empty list.")


class Student(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        if os.environ.get("LT_CA_BUNDLE"):   # behind a TLS-inspecting proxy: trust its CA (locust ignores REQUESTS_CA_BUNDLE)
            self.client.verify = os.environ["LT_CA_BUNDLE"]
        self.i = next(_next)
        for attempt in range(6):          # a student who sees "too many requests" waits and tries again
            with self.client.post("/api/auth/join", json={"token": TOKENS[self.i]}, name="join", catch_response=True) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    r.failure(f"{r.status_code} on join (retried)")
                    time.sleep(5 * (attempt + 1))
                    continue
                break
        j = r.json()
        self.sid, self.h = j["session_id"], {"x-csrf-token": j["csrf_token"]}
        self.client.post(f"/api/sessions/{self.sid}/start", json={"consent": True}, headers=self.h, name="start")
        self.client.get(f"/api/sessions/{self.sid}", name="session (load)")
        now = time.time()
        # stagger so 600 students do not act in lock-step
        self.due = {"beat": now + random.uniform(1, 20), "still": now + random.uniform(5, 60), "focus": now + random.uniform(10, 120),
                    "prompt": now + random.uniform(5, 60), "run": now + random.uniform(60, 180), "refresh": now + random.uniform(60, 300)}
        self.prompted = False
        self.sse = gevent.spawn(self._stream)

    def on_stop(self):
        self.sse.kill(block=False)

    def _stream(self):
        """Holds the SSE connection open like the browser does; reconnects after a drop."""
        while True:
            t = time.time()
            try:
                with self.client.get(f"/api/sessions/{self.sid}/events?after=0", stream=True, name="events (SSE connect)",
                                     catch_response=True, timeout=600) as r:
                    r.success()
                    for _ in r.iter_lines():
                        pass
            except Exception as e:  # noqa: BLE001
                events.request.fire(request_type="SSE", name="events (dropped)", response_time=(time.time() - t) * 1000,
                                    response_length=0, exception=e, context={})
            gevent.sleep(2)

    @task
    def work(self):
        now = time.time()
        if now >= self.due["beat"]:
            self.due["beat"] = now + 20
            self.client.post(f"/api/sessions/{self.sid}/heartbeat", headers=self.h, name="monitoring heartbeat",
                             json={"visible": True, "focused": True, "fullscreen": True, "extended": False, "camera": True, "devtools": False})
        if now >= self.due["still"]:
            self.due["still"] = now + 60
            self.client.post(f"/api/sessions/{self.sid}/proctor/snapshot", headers=self.h, name="proctor still (11 KB)",
                             json={"kind": "periodic", "image": STILL, "meta": {}})
        if now >= self.due["focus"]:
            self.due["focus"] = now + 120
            self.client.post(f"/api/sessions/{self.sid}/integrity", headers=self.h, name="integrity signal",
                             json={"type": random.choice(["focus_lost", "focus_gained"]), "meta": {}})
        if PROMPTS and now >= self.due["prompt"]:
            self.due["prompt"] = now + 240
            with self.client.post(f"/api/sessions/{self.sid}/ai/requests", headers=self.h, name="AI prompt (replay)",
                                  json={"text": PROMPT, "idempotency_key": uuid.uuid4().hex, "keys": len(PROMPT)}, catch_response=True) as r:
                if r.status_code in (200, 202):
                    self.prompted = True
                    r.success()
                elif r.status_code == 409:   # a previous answer still streaming: the browser would wait too
                    r.success()
        if RUN_EVERY and now >= self.due["run"] and self.prompted:
            self.due["run"] = now + RUN_EVERY
            t0 = time.time()
            r = self.client.post(f"/api/sessions/{self.sid}/runs", headers=self.h, json={"kind": "PUBLIC"}, name="run tests (submit)")
            if r.status_code == 200:
                rid = r.json().get("id")
                while time.time() - t0 < 120:
                    runs = self.client.get(f"/api/sessions/{self.sid}/runs", name="run tests (poll)").json()
                    mine = next((x for x in runs if x.get("id") == rid), {}) if isinstance(runs, list) else {}
                    if mine.get("status") not in (None, "QUEUED", "RUNNING"):
                        ok = bool(mine.get("public"))
                        events.request.fire(request_type="RUN", name="run tests (end-to-end)", response_time=(time.time() - t0) * 1000,
                                            response_length=0, exception=None if ok else Exception(f"run {mine.get('status')}"), context={})
                        break
                    gevent.sleep(1.5)
        if now >= self.due["refresh"]:
            self.due["refresh"] = now + 300
            self.client.get(f"/api/sessions/{self.sid}", name="session (refresh)")
