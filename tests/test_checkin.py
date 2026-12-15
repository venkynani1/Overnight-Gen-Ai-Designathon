"""Phone check-in: QR link, ID read on the phone, strict room scan, laptop follows along, Start unlocks when done."""
from conftest import Api

import base64
JPEG = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 64).decode()
PROCTOR = {"enabled": True, "tab_switch": True, "fullscreen": False, "paste": True, "webcam": False, "microphone": False,
           "identity": False, "id_check": True, "room_scan": True, "max_warnings": 50, "policy": "flag"}
IDC = {"id_type": "PAN", "name_on_id": "PHONE CANDIDATE", "number_last4": "234F", "masked_image": JPEG, "id_face_embedding": None,
       "qr_data": None, "ocr_confidence": 80}


def test_phone_checkin_unlocks_start_only_when_the_room_is_clear(admin):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "Phone check-in", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidates": [{"email": "phone-1@test.invalid", "name": "Phone Candidate"}],
                                        "proctoring": PROCTOR})
    assert r.status_code == 200, r.text
    cand = Api()
    sid = cand.join(r.json()["sessions"][0]["join_token"])
    # without the room scan, start is refused
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).json()["error"]["code"] in ("id_check_required", "room_scan_required")
    q = cand.post(f"/api/sessions/{sid}/checkin", {}).json()
    tok = q["url"].rsplit("/m/", 1)[1]
    assert q["checkin"]["need"] == {"id": True, "room": True}
    phone = Api()                                            # the phone has no login, only the link
    opened = phone.c.get(f"/api/m/{tok}").json()
    assert opened["candidate"] == "Phone Candidate" and len(opened["rooms"]) == 5
    assert cand.get(f"/api/sessions/{sid}/checkin").json()["checkin"]["status"] == "OPENED"
    assert phone.c.post(f"/api/m/{tok}/id", json=IDC).status_code == 200
    rooms = ["room_front", "room_left", "room_right", "room_behind", "desk"]
    # a person behind the candidate: refused, recorded, must be retaken
    bad = phone.c.post(f"/api/m/{tok}/photo", json={"kind": "room_behind", "image": JPEG, "people": 1, "phones": 0, "screens": 0, "books": 0}).json()
    assert bad["ok"] is False and "person" in bad["problem"]
    for k in rooms:
        assert phone.c.post(f"/api/m/{tok}/photo", json={"kind": k, "image": JPEG, "people": 0, "phones": 0, "screens": 1 if k == "desk" else 0, "books": 0}).json()["ok"]
    assert phone.c.post(f"/api/m/{tok}/done").json()["checkin"]["complete"] is True
    lap = cand.get(f"/api/sessions/{sid}/checkin").json()["checkin"]
    assert lap["complete"] and lap["id_summary"]["id_type"] == "PAN" and set(lap["photos"]) == set(rooms)
    # the phone ID counts as the ID check: start works with no ID in the request
    st = cand.post(f"/api/sessions/{sid}/start", {"consent": True})
    assert st.status_code == 200, st.text
    assert phone.c.get(f"/api/m/{tok}").status_code == 409          # closed once the attempt starts
    ev = admin.get(f"/api/review/sessions/{sid}/proctor").json()
    kinds = {x.get("event_type") for x in ev.get("snapshots", [])}
    assert {f"checkin_{k}" for k in rooms} <= kinds, kinds
    assert Api().c.get("/api/m/not-a-token").status_code == 410


def test_evidence_clips_only_around_serious_signals_and_capped(admin):
    import base64 as b64
    webm = "data:video/webm;base64," + b64.b64encode(b"\x1a\x45\xdf\xa3" + b"\x00" * 200).decode()
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    p = {"enabled": True, "webcam": True, "microphone": True, "evidence_clips": True, "max_warnings": 50, "policy": "flag"}
    r = admin.post("/api/assessments", {"title": "Clips", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": ["clips-1@test.invalid"], "proctoring": p})
    cand = Api()
    sid = cand.join(r.json()["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/proctor/clip", {"video": webm, "event_type": "tab_hidden", "seconds": 9}).status_code == 422   # not serious
    assert cand.post(f"/api/sessions/{sid}/proctor/clip", {"video": "data:video/webm;base64,AAAA", "event_type": "phone_detected", "seconds": 9}).status_code == 422
    for i in range(11):
        out = cand.post(f"/api/sessions/{sid}/proctor/clip", {"video": webm, "event_type": "phone_detected", "seconds": 12}).json()
    assert out == {"saved": False, "reason": "limit"}                     # at most 10 per attempt
    ev = admin.get(f"/api/review/sessions/{sid}/proctor").json()
    clips = [s for s in ev["snapshots"] if s["kind"] == "clip"]
    assert len(clips) == 10 and clips[0]["meta"] == {"seconds": 12, "audio": True} and clips[0]["image"]
    # an assessment without clips refuses them
    r2 = admin.post("/api/assessments", {"title": "No clips", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                         "warn_thresholds": [0.7, 0.9], "candidate_emails": ["clips-2@test.invalid"], "proctoring": {**p, "evidence_clips": False}})
    c2 = Api()
    s2 = c2.join(r2.json()["sessions"][0]["join_token"])
    assert c2.post(f"/api/sessions/{s2}/proctor/clip", {"video": webm, "event_type": "phone_detected", "seconds": 9}).json()["error"]["code"] == "clips_off"


def test_new_face_signals_are_accepted_and_reviewed(admin):
    """Eyes off the screen, repeated head turning and mouth movement are review signals with evidence stills."""
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    pr = {**PROCTOR, "id_check": False, "room_scan": False, "webcam": True}
    r = admin.post("/api/assessments", {"title": "Face signals", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": ["face-sig@test.invalid"], "proctoring": pr})
    cand = Api()
    sid = cand.join(r.json()["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    for t in ("eyes_off_screen", "head_turning", "lip_movement"):
        assert cand.post(f"/api/sessions/{sid}/integrity", {"type": t, "meta": {"seconds": 3}}).status_code == 200, t
        assert cand.post(f"/api/sessions/{sid}/proctor/snapshot", {"kind": "event", "event_type": t, "image": JPEG, "meta": {}}).status_code == 200, t
    assert cand.post(f"/api/sessions/{sid}/integrity", {"type": "made_up_signal", "meta": {}}).status_code == 422
