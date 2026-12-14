from datetime import datetime, timedelta, timezone

from score_study import score

T0 = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)


def at(s):
    return (T0 + timedelta(seconds=s)).isoformat()


def test_scoring_counts_hits_misses_and_false_alarms():
    truth = [{"session_id": "s1", "signal": "phone_detected", "start_s": "100", "end_s": "130"},
             {"session_id": "s1", "signal": "phone_detected", "start_s": "400", "end_s": "420"},
             {"session_id": "s1", "signal": "looking_away", "start_s": "200", "end_s": "215"}]
    dets = {"s1": [{"type": "phone_detected", "at": at(110)}, {"type": "phone_detected", "at": at(118)},   # one behaviour, counted once
                   {"type": "phone_detected", "at": at(700)},                                           # false alarm
                   {"type": "looking_away", "at": at(224)}]}                                            # within tolerance
    r = score(truth, dets, {"s1": T0})
    assert (r["phone_detected"]["tp"], r["phone_detected"]["fp"], r["phone_detected"]["fn"]) == (1, 1, 1)
    assert r["looking_away"]["recall"] == 1.0
