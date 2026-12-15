"""Server-side integrity controls that do not trust the browser.

The browser reports what it sees (tab hidden, second screen, camera labels), but anything a candidate can switch off in
developer tools is backed here by a check the server makes itself:

* Debug-round code lock: once the planted bug is in place, a candidate can no longer read the BUILD-stage code back
  (earlier snapshots, the assistant's code, its streamed text). Staff keep full access for review.
* Monitoring heartbeat: the page reports its state every 20 s. If the candidate keeps working while the reports stop,
  the attempt is flagged "monitoring went silent" (blocked requests, disabled scripts).
* Large edits: a DEBUG save that inserts or replaces a large block at once is flagged, however it was inserted.
* Typed prompts: a prompt whose length far exceeds the keys typed for it is flagged.

Every signal is review evidence with a severity. None of them changes a score.
"""
from __future__ import annotations

import difflib
from datetime import timedelta

from sqlalchemy import event as sa_event
from sqlalchemy import select, update

from . import models as m
from .events import integrity
from .service import utcnow

# High: strong evidence of outside help or tampering. Medium: worth a look. Low: context only.
SEVERITY = {
    "phone_detected": "high", "multiple_faces": "high", "second_screen": "high", "monitoring_silent": "high",
    "virtual_camera": "high", "multiple_tabs": "high", "camera_off": "high",
    "tab_hidden": "medium", "fullscreen_exit": "medium", "face_missing": "medium", "large_paste": "medium",
    "large_edit": "medium", "prompt_not_typed": "medium", "devtools_suspected": "medium", "mic_off": "medium",
    "snapshot_restore": "medium", "identity_unverified": "medium", "liveness_failed": "medium",
    "identity_mismatch": "high",
    "id_qr_invalid": "high",
    "id_name_mismatch": "medium",
    "id_face_mismatch": "medium",
    "id_qr_mismatch": "medium",
    "id_check_missing": "medium",
    "monitoring_degraded": "medium", "background_noise": "low", "voice_detected": "medium",
    "head_turning": "medium", "lip_movement": "medium", "eyes_off_screen": "low",
    "screen_share_stopped": "high", "stopped_by_proctor": "high", "live_evidence": "medium",
    "room_scan_issue": "medium", "evidence_clip": "low",
}
SEVERITY_WEIGHT = {"high": 10, "medium": 3, "low": 1}
# Lifecycle records kept in the same table; they are not monitoring signals.
NOT_SIGNALS = {"session_start", "proctoring_consent", "proctoring_auto_submit", "debug_round_started", "generated_code_applied",
               "stage_change", "clock_paused", "admin_resume", "focus_gained", "fullscreen_return", "reconnect"}

HEARTBEAT_S = 20             # the page reports this often
SILENT_AFTER_S = 70          # no report for this long while working = silent
SILENT_REFLAG_S = 300        # at most one "silent" flag per 5 minutes
LARGE_EDIT_CHARS = 300       # inserted or replaced characters in one DEBUG save
LARGE_EDIT_SHARE = 0.5       # or more than half of the lines changed
PROMPT_MIN_CHARS = 40        # shorter prompts are not judged
PROMPT_TYPED_SHARE = 0.5     # keys typed must be at least half of the characters sent


def severity_of(type_: str) -> str:
    return SEVERITY.get(type_, "low")


def risk(high: int, medium: int, low: int) -> dict:
    raw = SEVERITY_WEIGHT["high"] * high + SEVERITY_WEIGHT["medium"] * medium + SEVERITY_WEIGHT["low"] * low
    level = "high" if high >= 2 or raw >= 30 else "medium" if high or raw >= 10 else "low"
    return {"high": high, "medium": medium, "low": low, "risk_score": min(100, raw), "risk_level": level}


def session_risk(s: m.Session) -> dict:
    return risk(s.integrity_high or 0, s.integrity_medium or 0, s.integrity_low or 0)


@sa_event.listens_for(m.IntegrityEvent, "after_insert")
def _count_signal(mapper, connection, target):
    """Keeps the per-attempt counters in step with the log, inside the same transaction as the insert."""
    if target.type in NOT_SIGNALS:
        return
    col = {"high": m.Session.integrity_high, "medium": m.Session.integrity_medium, "low": m.Session.integrity_low}[severity_of(target.type)]
    connection.execute(update(m.Session).where(m.Session.id == target.session_id)
                       .values({col.key: col + 1, "last_signal_type": target.type, "last_signal_at": target.created_at or utcnow()}))


def backfill_sql() -> list[str]:
    """Idempotent recount from the log, run by the schema step (for attempts recorded before the counters existed)."""
    q = lambda xs: ",".join("'" + x + "'" for x in sorted(xs))
    hi = [k for k, v in SEVERITY.items() if v == "high"]
    me = [k for k, v in SEVERITY.items() if v == "medium"]
    return [
        f"""UPDATE sessions s SET integrity_high = c.h, integrity_medium = c.m, integrity_low = c.l, last_signal_at = c.at
            FROM (SELECT session_id, SUM(CASE WHEN type IN ({q(hi)}) THEN 1 ELSE 0 END) AS h,
                         SUM(CASE WHEN type IN ({q(me)}) THEN 1 ELSE 0 END) AS m,
                         SUM(CASE WHEN type NOT IN ({q(hi + me)}) THEN 1 ELSE 0 END) AS l, MAX(created_at) AS at
                  FROM integrity_events WHERE type NOT IN ({q(NOT_SIGNALS)}) GROUP BY session_id) c
            WHERE s.id = c.session_id AND (s.integrity_high, s.integrity_medium, s.integrity_low) IS DISTINCT FROM (c.h, c.m, c.l)""",
        f"""UPDATE sessions s SET last_signal_type = c.type
            FROM (SELECT DISTINCT ON (session_id) session_id, type FROM integrity_events WHERE type NOT IN ({q(NOT_SIGNALS)})
                  ORDER BY session_id, created_at DESC) c
            WHERE s.id = c.session_id AND s.last_signal_type IS DISTINCT FROM c.type""",
    ]


def summarise(types: list[str]) -> dict:
    """High/medium/low counts and a 0-100 risk score for one attempt (advisory; never a penalty)."""
    counts = {"high": 0, "medium": 0, "low": 0}
    for t in types:
        if t not in NOT_SIGNALS:
            counts[severity_of(t)] += 1
    raw = sum(SEVERITY_WEIGHT[k] * v for k, v in counts.items())
    level = "high" if counts["high"] >= 2 or raw >= 30 else "medium" if counts["high"] or raw >= 10 else "low"
    return {**counts, "risk_score": min(100, raw), "risk_level": level}


def debug_locked(ctx, sess: m.Session) -> bool:
    """A candidate in the debug round may not read the code they had before the bug was planted."""
    return ctx.user.role == "CANDIDATE" and sess.stage == "DEBUG"


def _monitored(sess: m.Session) -> bool:
    return bool((sess.proctoring or {}).get("enabled"))


def _recent(db, sess: m.Session, type_: str, seconds: int) -> bool:
    since = utcnow() - timedelta(seconds=seconds)
    return db.execute(select(m.IntegrityEvent.id).where(m.IntegrityEvent.session_id == sess.id, m.IntegrityEvent.type == type_,
                                                        m.IntegrityEvent.created_at >= since).limit(1)).first() is not None


def check_monitoring(db, sess: m.Session) -> None:
    """Called on candidate activity (save, prompt, run). Flags work done while the page's monitoring was silent."""
    if not _monitored(sess) or sess.status != "ACTIVE" or not sess.started_at:
        return
    now = utcnow()
    if (now - sess.started_at).total_seconds() < SILENT_AFTER_S + 20:
        return
    last = sess.last_heartbeat_at
    gap = (now - last).total_seconds() if last else (now - sess.started_at).total_seconds()
    if gap > SILENT_AFTER_S and not _recent(db, sess, "monitoring_silent", SILENT_REFLAG_S):
        integrity(db, sess.id, "monitoring_silent", {"seconds": int(gap)})


def record_heartbeat(db, sess: m.Session, state: dict) -> list[str]:
    """Stores the time of the report and turns state the page should already have reported into a signal, in case
    the event itself was suppressed. Returns the signal types recorded."""
    sess.last_heartbeat_at = utcnow()
    out = []
    p = sess.proctoring or {}
    if state.get("extended") is True and p.get("fullscreen") and not _recent(db, sess, "second_screen", 120):
        integrity(db, sess.id, "second_screen", {"source": "heartbeat"})
        out.append("second_screen")
    if state.get("devtools") is True and not _recent(db, sess, "devtools_suspected", 300):
        integrity(db, sess.id, "devtools_suspected", {"source": "heartbeat"})
        out.append("devtools_suspected")
    from .identity import due
    if due(sess) and not _recent(db, sess, "identity_unverified", 900):   # the page stopped re-checking the face
        integrity(db, sess.id, "identity_unverified", {"reason": "no face re-check for over 15 minutes"})
        out.append("identity_unverified")
    return out


def check_large_edit(db, sess: m.Session, before: str, after: str) -> None:
    """DEBUG saves only: a large block arriving in one save is flagged whether or not the browser saw a paste."""
    if sess.stage != "DEBUG":
        return
    a, b = before.splitlines(), after.splitlines()
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    inserted = changed_lines = 0
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op in ("insert", "replace"):
            inserted += sum(len(x) + 1 for x in b[j1:j2])
            changed_lines += max(i2 - i1, j2 - j1)
        elif op == "delete":
            changed_lines += i2 - i1
    share = changed_lines / max(1, len(a))
    if inserted >= LARGE_EDIT_CHARS or (share >= LARGE_EDIT_SHARE and changed_lines >= 6):
        integrity(db, sess.id, "large_edit", {"chars": inserted, "lines": changed_lines})


def check_prompt_typed(db, sess: m.Session, text: str, keys: int | None, kept: int = 0) -> None:
    """A prompt much longer than the keys typed for it was inserted (console, script or bypassed paste block).
    `kept` is the part of the previous prompt left in the box and extended, which needs no typing."""
    n = max(0, len(text.strip()) - max(0, kept))
    if n < PROMPT_MIN_CHARS or not _monitored(sess):
        return
    if keys is None or keys < n * PROMPT_TYPED_SHARE:
        integrity(db, sess.id, "prompt_not_typed", {"chars": n, "keys": -1 if keys is None else int(keys)})
