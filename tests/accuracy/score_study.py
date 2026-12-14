"""Scores a recorded ground-truth study: precision, recall and F1 per signal.

Ground truth: a CSV (see ground_truth_template.csv) with one row per real behaviour, timed in seconds from the attempt's
start, labelled by two reviewers from the screen-and-camera recording. Detections: what HexaIQ recorded, read from the
staff evidence API. A detection counts as a true positive when it falls inside a labelled interval (plus TOLERANCE_S for
the hold window and upload delay); detections outside every interval are false positives; intervals with no detection
are false negatives. "Normal behaviour" scenarios (typing glance down, cough) have no rows, so any signal raised there
is a false positive.

    python tests/accuracy/score_study.py --base https://hexaiq-assess.vercel.app --email EVALUATOR --truth study.csv
"""
from __future__ import annotations

import argparse
import csv
import getpass
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "api"))
from forgeiq.study import precision_recall  # noqa: E402

TOLERANCE_S = 20
SIGNALS = {"phone_detected", "multiple_faces", "face_missing", "looking_away", "looking_down", "voice_detected", "identity_mismatch"}


def score(truth: list[dict], detections: dict[str, list[dict]], starts: dict[str, datetime]) -> dict:
    out = {}
    for sig in sorted(SIGNALS):
        tp = fp = fn = 0
        rows = [t for t in truth if t["signal"] == sig]
        for sid, evs in detections.items():
            ivs = [(float(t["start_s"]), float(t["end_s"])) for t in rows if t["session_id"] == sid]
            hit = [False] * len(ivs)
            for e in (e for e in evs if e["type"] == sig):
                at = (datetime.fromisoformat(e["at"]) - starts[sid]).total_seconds()
                k = next((i for i, (a, b) in enumerate(ivs) if a - 2 <= at <= b + TOLERANCE_S), None)
                if k is None:
                    fp += 1
                elif not hit[k]:
                    hit[k] = True
                    tp += 1
            fn += hit.count(False)
        if tp or fp or fn:
            out[sig] = precision_recall(tp, fp, fn)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--email", required=True)
    ap.add_argument("--truth", required=True)
    a = ap.parse_args()
    import httpx
    c = httpx.Client(base_url=a.base, timeout=60)
    c.post("/api/auth/login", json={"email": a.email, "password": getpass.getpass("Password: ")}).raise_for_status()
    truth = list(csv.DictReader(open(a.truth)))
    dets, starts = {}, {}
    for sid in sorted({t["session_id"] for t in truth}):
        ev = c.get(f"/api/review/sessions/{sid}/proctor").json()
        dets[sid] = ev["events"]
        st = next((e["at"] for e in ev["events"] if e["type"] == "proctoring_consent"), None) or ev["events"][0]["at"]
        starts[sid] = datetime.fromisoformat(st)
    res = score(truth, dets, starts)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
