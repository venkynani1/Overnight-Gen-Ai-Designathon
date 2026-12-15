"""Safe Exam Browser: config file, Config Key verification on every candidate request, keys never sent to the browser."""
import hashlib
import plistlib

from conftest import Api
from forgeiq import seb
from forgeiq.config import get_settings

PROCTOR = {"enabled": True, "tab_switch": True, "fullscreen": False, "paste": True, "webcam": False, "microphone": False,
           "identity": False, "seb": True, "seb_keys": ["ABCDEF0123"], "max_warnings": 50, "policy": "flag"}


class SebApi(Api):
    """A client that signs every request the way Safe Exam Browser does."""
    def __init__(self, key):
        super().__init__()
        self.key = key

    def _hdr(self, path):
        url = get_settings().public_url.rstrip("/") + path
        return {"X-SafeExamBrowser-ConfigKeyHash": hashlib.sha256((url + self.key).encode()).hexdigest()}

    def get(self, path, **kw):
        return self.c.get(path, headers=self._hdr(path), **kw)

    def post(self, path, body=None, **kw):
        return self.c.post(path, json=body or {}, headers={**self._hdr(path), "x-csrf-token": self.csrf}, **kw)


def test_config_key_is_stable_and_order_independent():
    a = {"b": 1, "A": {"z": True, "Y": [1, {"q": "x"}]}, "originatorVersion": "x"}
    b = {"A": {"Y": [1, {"q": "x"}], "z": True}, "b": 1, "originatorVersion": "other"}
    assert seb.config_key(a) == seb.config_key(b) and len(seb.config_key(a)) == 64


def test_seb_assessment_rejects_ordinary_browsers(admin):
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "SEB test", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": ["seb-1@test.invalid"], "proctoring": PROCTOR})
    assert r.status_code == 200, r.text
    aid, tok = r.json()["id"], r.json()["sessions"][0]["join_token"]
    f = admin.c.get(f"/api/assessments/{aid}/seb-config")
    assert f.status_code == 200 and f.headers["content-type"].startswith("application/seb")
    import gzip
    raw = gzip.decompress(f.content)                      # the SEB file format: gzip( "plnd" + gzip(plist) )
    assert raw[:4] == b"plnd"
    conf = plistlib.loads(gzip.decompress(raw[4:]))
    assert conf["startURL"].endswith("/login") and conf["URLFilterEnable"] is True and conf["allowScreenSharing"] is False
    key = f.headers["x-seb-config-key"]
    assert key == seb.config_key(conf)

    plain = Api()
    sid = plain.join(tok)
    page = plain.get(f"/api/sessions/{sid}")
    assert page.status_code == 200 and page.json()["proctoring"]["seb"] is True and page.json()["proctoring"]["in_seb"] is False
    assert "seb_keys" not in page.text and "ABCDEF0123" not in page.text
    r = plain.post(f"/api/sessions/{sid}/start", {"consent": True})
    assert r.status_code == 403 and r.json()["error"]["code"] == "seb_required"
    assert plain.c.get(f"/api/sessions/{sid}/seb-config").status_code == 200   # the candidate can download the file

    inside = SebApi(key)
    inside.c.cookies, inside.csrf = plain.c.cookies, plain.csrf
    assert inside.get(f"/api/sessions/{sid}").json()["proctoring"]["in_seb"] is True
    assert inside.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    pasted = SebApi("abcdef0123")   # a key pasted by the admin from SEB's Config Tool is accepted too
    pasted.c.cookies, pasted.csrf = plain.c.cookies, plain.csrf
    assert pasted.get(f"/api/sessions/{sid}/messages").status_code == 200
    assert plain.get(f"/api/sessions/{sid}/messages").status_code == 403


def test_candidate_file_signs_in_inside_seb_and_its_key_is_accepted(admin):
    """The invitation link works once (in the normal browser), so the candidate's file carries its own sign-in link:
    SEB opens straight into the attempt's checks. The old "block *" rule is gone (it blocked SEB's blank first page)."""
    import gzip
    from urllib.parse import urlparse
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "SEB launch", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": ["seb-2@test.invalid"], "proctoring": PROCTOR})
    tok = r.json()["sessions"][0]["join_token"]
    plain = Api()
    sid = plain.join(tok)
    f = plain.c.get(f"/api/sessions/{sid}/seb-config")
    raw = gzip.decompress(f.content)
    conf = plistlib.loads(gzip.decompress(raw[4:]))
    assert "/api/seb/start?t=" in conf["startURL"] and all(x["expression"] != "*" for x in conf["URLFilterRules"])
    start = urlparse(conf["startURL"])
    # SEB opens the start page with no cookies: it is signed in and sent to the checks
    inside = SebApi(seb.config_key(conf))
    go = inside.c.get(f"{start.path}?{start.query}", follow_redirects=False)
    assert go.status_code == 302 and go.headers["location"].endswith(f"/session/{sid}/preflight"), go.headers
    # the web app uses this cookie to keep SEB on this attempt's pages only (web/src/proxy.ts)
    assert f"hexaiq_seb={sid}" in go.headers.get("set-cookie", "")
    inside.csrf = inside.c.get("/api/auth/me").json()["csrf_token"]
    view = inside.get(f"/api/sessions/{sid}").json()["proctoring"]
    assert view["in_seb"] is True and view["fullscreen"] is False      # SEB is itself full screen, one display
    assert inside.post(f"/api/sessions/{sid}/start", {"consent": True}).status_code == 200
    # an unknown or expired link signs nobody in
    bad = Api().c.get("/api/seb/start?t=nope", follow_redirects=False)
    assert bad.status_code == 302 and bad.headers["location"].endswith("/seb/quit?reason=expired")


def test_assessment_with_an_opened_seb_file_can_still_be_deleted(admin):
    """A candidate who only downloaded the SEB file (nothing started) leaves an SEB launch row; Delete removes it too."""
    vid = next(c for c in admin.get("/api/challenges").json() if c["slug"] == "payment-settlement")["versions"][-1]["id"]
    r = admin.post("/api/assessments", {"title": "SEB delete", "challenge_version_id": vid, "token_budget": 15000, "time_limit_s": 2700,
                                        "warn_thresholds": [0.7, 0.9], "candidate_emails": ["seb-del@test.invalid"], "proctoring": PROCTOR})
    aid, tok = r.json()["id"], r.json()["sessions"][0]["join_token"]
    plain = Api()
    sid = plain.join(tok)
    assert plain.c.get(f"/api/sessions/{sid}/seb-config").status_code == 200
    d = admin.c.delete(f"/api/assessments/{aid}", headers={"x-csrf-token": admin.csrf})
    assert d.status_code == 200, d.text
    assert all(a["id"] != aid for a in admin.get("/api/assessments").json())
