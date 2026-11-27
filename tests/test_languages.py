"""JavaScript support and camera/microphone/identity proctoring."""
import json

from conftest import ROOT, Api, apply_last, ask, run
from forgeiq import languages
from forgeiq.runner import get_runner, run_one
from test_enterprise import BASE

PHOTO = "data:image/jpeg;base64," + "A" * 400


import pytest
from forgeiq.config import get_settings


@pytest.fixture(autouse=True)
def _javascript_flag(request):
    """JavaScript is parked behind ENABLE_JAVASCRIPT; these tests exercise the preserved implementation."""
    on = "flag_off" not in request.node.name
    old, get_settings().enable_javascript = get_settings().enable_javascript, on
    yield
    get_settings().enable_javascript = old


def test_flag_off_javascript_is_not_offered_for_new_assessments(admin):
    assert languages.supported("payment-settlement") == ["python"]
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "jsoff@test.invalid"}], languages=["python", "javascript"]))
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_language"


def test_javascript_packs_pass_all_tests_and_variants_are_valid_debug_starters():
    r = get_runner()
    for path in sorted((ROOT / "fixtures" / "challenges").glob("*.json")):
        doc = json.loads(path.read_text())
        if ("javascript", doc["slug"]) not in languages.REFERENCE:
            continue   # the three Phase 4 challenges are Python-only (JavaScript is parked)
        doc["tests"] = [t for t in doc["tests"] if "large" not in t["tags"]]   # totals above 2^53 are a Python-only case
        ref, variant = languages.REFERENCE[("javascript", doc["slug"])], languages.VARIANT[("javascript", doc["slug"])]
        assert all(run_one(r, ref, t["input"], t["expected"], "javascript")["outcome"] == "PASS" for t in doc["tests"]), path.name
        dbg = {t["key"]: (run_one(r, variant, t["input"], t["expected"], "javascript")["outcome"], t["tags"], t["visibility"]) for t in doc["tests"] if t["suite"] == "DEBUG"}
        assert any(o == "FAIL" and "defect" in tags and vis == "PUBLIC" for o, tags, vis in dbg.values()), path.name
        assert all(o == "PASS" for o, tags, _ in dbg.values() if "stable" in tags), path.name
        assert languages.supported(doc["slug"]) == ["python", "javascript"] or set(languages.supported(doc["slug"])) == {"python", "javascript"}
    loop = run_one(r, "function solve(p) { while (true) {} }", {}, {}, "javascript")
    net = run_one(r, "function solve(p) { try { require('child_process').execSync('getent hosts example.com'); return {net:'OPEN'} } catch (e) { return {net:'BLOCKED'} } }", {}, {"net": "BLOCKED"}, "javascript")
    assert loop["outcome"] == "TIMEOUT" and net["outcome"] == "PASS"


def test_javascript_session_end_to_end_with_prepared_debug_variant(admin, evaluator):
    assert admin.post("/api/assessments", BASE(admin, candidates=[{"email": "x1@test.invalid"}], languages=["rust"])).status_code == 422
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "js1@test.invalid"}], languages=["python", "javascript"])).json()
    cand = Api()
    sid = cand.join(r["sessions"][0]["join_token"])
    pre = cand.get(f"/api/sessions/{sid}").json()
    assert pre["languages"] == ["python", "javascript"]
    assert cand.post(f"/api/sessions/{sid}/start", {"language": "go"}).status_code == 422
    st = cand.post(f"/api/sessions/{sid}/start", {"language": "javascript"}).json()
    assert st["language"] == "javascript" and "function solve" in st["code"] and "JavaScript" in st["runtime_label"]
    assert ask(cand, sid, "Write solve(payload) that sums settled events up to the cutoff, counts each transaction_id once and returns net_paise, count and sorted transaction_ids.").json()["state"] == "COMPLETED"
    code = apply_last(cand, sid)["content"]
    assert "function solve" in code and "def solve" not in code
    assert run(cand, sid, "CHECK")["all_passed"]
    st = cand.post(f"/api/sessions/{sid}/debug/start").json()
    assert st["stage"] == "DEBUG" and st["code_origin"] == "PREPARED_VARIANT" and st["debug"]["variant_label"] == "Prepared debug variant"
    assert any(t["outcome"] == "FAIL" for t in run(cand, sid, "PUBLIC")["public"])
    fixed = st["code"].replace(">= payload.cutoff_s", "> payload.cutoff_s")
    assert cand.put(f"/api/sessions/{sid}/code", {"content": fixed, "expected_revision": st["code_revision"]}).status_code == 200
    assert run(cand, sid, "CHECK")["all_passed"]
    cand.post(f"/api/sessions/{sid}/submit", {})
    ev = evaluator.get(f"/api/review/sessions/{sid}").json()
    comp = ev["scorecard"]["components"]
    assert ev["session"]["language"] == "javascript" and comp["TEST_CASES"]["points"] == 30 and comp["DEBUG_TEST_CASES"]["points"] == 20


def test_camera_microphone_and_identity_require_consent_and_are_staff_only(admin, evaluator):
    proctoring = {"enabled": True, "tab_switch": False, "fullscreen": False, "paste": False, "webcam": True, "microphone": True, "identity": True, "max_warnings": 1, "policy": "flag"}
    r = admin.post("/api/assessments", BASE(admin, candidates=[{"email": "cam1@test.invalid"}], proctoring=proctoring)).json()
    cand = Api()
    sid = cand.join(r["sessions"][0]["join_token"])
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True}).json()["error"]["code"] == "identity_required"
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": False, "identity_name": "Cam One", "identity_photo": PHOTO}).json()["error"]["code"] == "identity_required"
    assert cand.post(f"/api/sessions/{sid}/start", {"consent": True, "identity_name": "Cam One", "identity_photo": "data:text/html;base64,AAAA"}).status_code == 422
    st = cand.post(f"/api/sessions/{sid}/start", {"consent": True, "identity_name": "Cam One", "identity_photo": PHOTO}).json()
    assert st["status"] == "ACTIVE" and st["proctoring"]["webcam"] and "identity_photo" not in json.dumps(st) and PHOTO not in json.dumps(st)
    a = cand.post(f"/api/sessions/{sid}/integrity", {"type": "camera_off", "meta": {}}).json()
    b = cand.post(f"/api/sessions/{sid}/integrity", {"type": "mic_off", "meta": {}}).json()
    assert (a["violations"], a["action"], b["violations"], b["action"]) == (1, "warned", 2, "flagged")
    ev = evaluator.get(f"/api/review/sessions/{sid}").json()
    assert ev["session"]["identity"] == {"name": "Cam One", "photo": PHOTO}
    types = [i["type"] for i in ev["integrity"]]
    assert {"proctoring_consent", "camera_off", "mic_off"} <= set(types)
    other = Api()
    other.join(admin.post("/api/assessments", BASE(admin, candidates=[{"email": "cam2@test.invalid"}])).json()["sessions"][0]["join_token"])
    assert other.get(f"/api/review/sessions/{sid}").status_code == 403 and other.get(f"/api/sessions/{sid}").status_code == 404
