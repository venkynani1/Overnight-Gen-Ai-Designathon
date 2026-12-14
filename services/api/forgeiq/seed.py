"""Seed and reset commands.

  python -m forgeiq.seed core        organisation, demo accounts, four validated challenges
  python -m forgeiq.seed synthetic   five SYNTHETIC candidate histories
  python -m forgeiq.seed all         both
  python -m forgeiq.seed reset       drop and recreate everything (demo databases only)
"""
from __future__ import annotations

import json
import pathlib
import sys
import zlib
from datetime import datetime, timedelta

from sqlalchemy import select, text

from . import models as m
from . import mutation, scoring
from .auth import hash_password
from .config import get_settings
from .db import Base, engine, session_scope

_HERE = pathlib.Path(__file__).resolve()
FIXTURES = next((p for p in (_HERE.parents[1] / "fixtures", _HERE.parents[3] / "fixtures") if p.exists()), _HERE.parents[1] / "fixtures")
DEMO_ORG = "ForgeIQ Demo Org"
DEFAULT_RUBRIC = json.loads((FIXTURES / "challenges" / "payment-settlement.json").read_text())["rubric"] \
    if (FIXTURES / "challenges" / "payment-settlement.json").exists() else {}


def load_challenge(db, org: m.Organization, path: pathlib.Path, validate: bool = True) -> m.ChallengeVersion:
    doc = json.loads(path.read_text())
    ch = db.execute(select(m.Challenge).where(m.Challenge.slug == doc["slug"])).scalar_one_or_none()
    version = 1
    if ch:
        published = [v for v in ch.versions if v.status == "PUBLISHED"]
        have = {(t.suite, t.key) for t in published[-1].tests} if published else set()
        if published and {(t["suite"], t["key"]) for t in doc["tests"]} <= have:
            return published[-1]
        # The fixture gained tests: published versions are immutable, so the new content becomes a NEW version.
        version = max(v.version for v in ch.versions) + 1
    else:
        ch = m.Challenge(org_id=org.id, slug=doc["slug"], title=doc["title"], difficulty=doc["difficulty"])
        db.add(ch)
        db.flush()
    cv = m.ChallengeVersion(challenge_id=ch.id, version=version, statement_md=doc["statement_md"], contract=doc["contract"],
                            starter_code=doc["starter_code"], language=doc["language"], rubric=doc["rubric"],
                            rubric_version=doc["rubric_version"], time_limit_s=doc["time_limit_s"], token_budget=doc["token_budget"],
                            warn_thresholds=doc["warn_thresholds"], ai_policy=doc["ai_policy"], debug_policy=doc["debug_policy"])
    for i, t in enumerate(doc["tests"]):
        cv.tests.append(m.TestCase(suite=t["suite"], visibility=t["visibility"], key=t["key"], name=t["name"], input=t["input"],
                                   expected=t["expected"], weight=t["weight"], tags=t["tags"], ordinal=i))
    for i, r in enumerate(doc["bug_recipes"]):
        cv.bug_recipes.append(m.BugRecipe(ordinal=i, operator=r["operator"], params=r["params"],
                                          description_private=r.get("description_private", ""), variant_code=r.get("variant_code")))
    cv.reference = m.ReferenceSolution(code=doc["reference_code"])
    db.add(cv)
    db.flush()
    if validate:
        from .validation import validate_version
        cv.validation_report = validate_version(cv)
        if cv.validation_report["ok"]:
            cv.status, cv.published_at = "PUBLISHED", m.now()
            print(f"  published {doc['slug']} v{version} (validated on the runner)")
        else:
            print(f"  {doc['slug']} left as DRAFT — validation failed: {cv.validation_report['errors']}")
    return cv


def seed_core(db, validate: bool = True, only: str | None = None, reset_passwords: bool = False) -> m.Organization:
    s = get_settings()
    org = db.execute(select(m.Organization).where(m.Organization.name == DEMO_ORG)).scalar_one_or_none()
    if org is None:
        org = m.Organization(name=DEMO_ORG)
        db.add(org)
        db.flush()
    accounts = [(s.seed_admin_email, "HexaIQ Admin", "ADMIN", s.seed_admin_password),
                (s.seed_candidate_email, "Demo Candidate", "CANDIDATE", s.seed_candidate_password)]
    if s.enable_evaluator_role:
        accounts.append((s.seed_evaluator_email, "Eva Evaluator", "EVALUATOR", s.seed_evaluator_password))
    for email, name, role, pw in accounts:
        email = email.lower().strip()
        if not pw or len(pw) < 8:
            raise SystemExit(f"Set SEED_{role}_PASSWORD (at least 8 characters) in the environment before seeding.")
        u = db.execute(select(m.User).where(m.User.email == email)).scalar_one_or_none()
        if u is None:
            db.add(m.User(org_id=org.id, email=email, display_name=name, role=role, password_hash=hash_password(pw)))
        elif reset_passwords:
            u.password_hash, u.role, u.display_name = hash_password(pw), role, name
    db.flush()
    from .cost import CATALOGUE_PROFILES
    for p in CATALOGUE_PROFILES:   # list prices so live usage gets a calculated cost instead of "cost unavailable"
        if not db.get(m.PricingVersion, p["id"] + "@" + p["verified_on"]):
            db.add(m.PricingVersion(id=p["id"] + "@" + p["verified_on"], provider="aicredits", model=p["model"], currency="INR", effective_date=p["verified_on"],
                                    input_per_mtok=float(p["input_per_mtok"]), output_per_mtok=float(p["output_per_mtok"]),
                                    cache_read_per_mtok=float(p["cache_read_per_mtok"]), cache_write_per_mtok=float(p["cache_write_per_mtok"]),
                                    is_synthetic=False, note=p["note"]))
    for path in sorted((FIXTURES / "challenges").glob("*.json")):
        if only is None or path.stem == only:   # hosted setup can load one challenge per request to stay inside time limits
            load_challenge(db, org, path, validate)
    return org


SYNTHETIC_FIXTURE = "synthetic_ticket_routing.json"


def seed_synthetic(db, org: m.Organization, fixture: str = SYNTHETIC_FIXTURE) -> m.Assessment | None:
    """Five labelled SYNTHETIC candidate histories. When the fixture names a live assessment on the same problem, the
    histories are attached to it (sessions in mode SYNTHETIC, kept out of every real metric and bill); otherwise a
    separate synthetic assessment is created. Running it twice adds nothing."""
    doc = json.loads((FIXTURES / "sessions" / fixture).read_text())
    ch = db.execute(select(m.Challenge).where(m.Challenge.slug == doc["challenge_slug"])).scalars().first()
    if ch is None:
        return None
    target = None
    if doc.get("attach_to_assessment"):
        target = db.execute(select(m.Assessment).join(m.ChallengeVersion, m.ChallengeVersion.id == m.Assessment.challenge_version_id)
                            .where(m.Assessment.org_id == org.id, m.Assessment.archived_at.is_(None), m.Assessment.is_synthetic.is_(False),
                                   m.ChallengeVersion.challenge_id == ch.id)
                            .order_by((m.Assessment.title == doc["attach_to_assessment"]).desc(), m.Assessment.created_at)).scalars().first()
    if target is not None:
        if db.execute(select(m.Session.id).where(m.Session.assessment_id == target.id, m.Session.mode == "SYNTHETIC")).first():
            return None
        asm, cv = target, db.get(m.ChallengeVersion, target.challenge_version_id)
    else:
        if db.execute(select(m.Assessment).where(m.Assessment.title == doc["title"])).first():
            return None
        cv = [v for v in ch.versions if v.status == "PUBLISHED"][-1]
    keys = {t.key for t in cv.tests}
    assert all(f in keys for c in doc["candidates"] for st in c["steps"] for f in st.get("fails", []) + st.get("final_fails", [])), \
        "the fixture's test ids must exist in the problem version"
    pr = doc["pricing"]
    if not db.get(m.PricingVersion, pr["id"]):
        db.add(m.PricingVersion(id=pr["id"], provider=doc["provider"], model=doc["model"], currency=pr["currency"],
                                effective_date=pr["effective_date"], input_per_mtok=pr["input_per_mtok"],
                                output_per_mtok=pr["output_per_mtok"], cache_read_per_mtok=pr["cache_read_per_mtok"],
                                cache_write_per_mtok=pr["cache_write_per_mtok"], is_synthetic=True, note=pr["note"]))
    base = datetime.fromisoformat(doc["base_time"])
    if target is None:
        for old in db.execute(select(m.Assessment).where(m.Assessment.is_synthetic, m.Assessment.archived_at.is_(None))).scalars():
            old.archived_at = m.now()   # earlier synthetic cohorts were authored for superseded rules; kept, but closed
        asm = m.Assessment(org_id=org.id, challenge_version_id=cv.id, title=doc["title"], provider=doc["provider"], model_id=doc["model"],
                           mode="SYNTHETIC", token_budget=doc["token_budget"], time_limit_s=doc["time_limit_s"],
                           warn_thresholds=doc["warn_thresholds"], is_synthetic=True, created_at=base,
                           prompt_limit=doc.get("prompt_limit", 50), token_target=doc.get("token_target"))
        db.add(asm)
        db.flush()
    tests = {s: [t for t in cv.tests if t.suite == s] for s in ("BUILD", "DEBUG")}
    recipes = [{"operator": r.operator, "params": r.params, "variant_code": r.variant_code, "ordinal": r.ordinal} for r in cv.bug_recipes]
    for ci, c in enumerate(doc["candidates"]):
        start = base + timedelta(hours=ci)
        tick = [0]

        def at(minute: float) -> datetime:
            tick[0] += 1
            return start + timedelta(minutes=minute, seconds=tick[0])

        u = m.User(org_id=org.id, email=f"{c['id'].lower()}-{doc['schema'].rsplit('/', 1)[-1]}@synthetic.invalid", display_name=c["name"], role="CANDIDATE", is_synthetic=True)
        db.add(u)
        db.flush()
        sess = m.Session(assessment_id=asm.id, candidate_id=u.id, challenge_version_id=cv.id, mode="SYNTHETIC", provider=doc["provider"],
                         model_id=doc["model"], token_budget=doc["token_budget"], warn_thresholds=doc["warn_thresholds"],
                         time_limit_s=doc["time_limit_s"], status="ACTIVE", stage="BUILD", started_at=start,
                         prompt_limit=doc.get("prompt_limit", 50), token_target=doc.get("token_target"),
                         deadline_at=start + timedelta(seconds=doc["time_limit_s"]), created_at=start,
                         runtime_snapshot={"runtime_label": "synthetic fixture (no execution)", "note": "SYNTHETIC"})
        db.add(sess)
        db.flush()
        seq = [0]

        def event(type_, payload, when):
            seq[0] += 1
            db.add(m.SessionEvent(session_id=sess.id, seq=seq[0], type=type_, payload={**payload, "synthetic": True}, created_at=when))

        def snapshot(code, origin, when, msg_id=None):
            sess.code_revision += 1
            sn = m.CodeSnapshot(session_id=sess.id, revision=sess.code_revision, content=code, sha256=mutation.sha(code),
                                parent_id=sess.current_snapshot_id, origin=origin, stage=sess.stage, source_message_id=msg_id, created_at=when)
            db.add(sn)
            db.flush()
            sess.current_snapshot_id = sn.id
            event("code.saved", {"revision": sn.revision, "origin": origin}, when)
            return sn

        def run(kind, fails, when):
            sn = db.get(m.CodeSnapshot, sess.current_snapshot_id)
            ts_ = [t for t in tests[sess.stage] if kind != "PUBLIC" or t.visibility == "PUBLIC"]
            r = m.ExecutionRun(session_id=sess.id, snapshot_id=sn.id, code_sha=sn.sha256, challenge_version_id=cv.id, suite=sess.stage,
                               kind=kind, stage=sess.stage, status="COMPLETED", is_synthetic=True, created_at=when, completed_at=when)
            db.add(r)
            db.flush()
            for t in ts_:
                db.add(m.TestResult(run_id=r.id, test_case_id=t.id, outcome="FAIL" if t.key in fails else "PASS"))
            r.total_weight = sum(t.weight for t in ts_)
            r.passed_weight = sum(t.weight for t in ts_ if t.key not in fails)
            r.total_count, r.passed_count = len(ts_), sum(1 for t in ts_ if t.key not in fails)
            event("run.completed", {"run_id": r.id, "kind": kind, "status": "COMPLETED"}, when)
            return r

        event("session.started", {}, start)
        snapshot(cv.starter_code, "STARTER", start)
        ordinal, last_run, n_req = 0, None, 0
        for st in c["steps"]:
            when = at(st["t"])
            if st["type"] == "prompt":
                ordinal += 1
                n_req += 1
                failing = [res_key for res_key in (last_run or {}).get("fails", []) if res_key.startswith(("P", "D1", "D2"))]
                cmsg = m.PromptMessage(session_id=sess.id, ordinal=ordinal, role="candidate", kind="SENT", stage=sess.stage, text=st["text"],
                                       evidence={"run_id": (last_run or {}).get("id"), "failing_public": failing,
                                                 "code_revision": sess.code_revision}, created_at=when)
                db.add(cmsg)
                db.flush()
                inp, out = st["usage"]
                req = m.ModelRequest(session_id=sess.id, idempotency_key=f"synthetic-{n_req}", purpose="WORKSPACE", provider=doc["provider"],
                                     model=doc["model"], state="COMPLETED", candidate_message_id=cmsg.id, input_estimate=inp, max_output=1500,
                                     reserved_tokens=inp + 1500, raw_usage={"input_tokens": inp, "output_tokens": out,
                                                                           "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
                                     processed_tokens=inp + out, usage_source=doc["usage_source"], requested_at=when,
                                     completed_at=when + timedelta(seconds=20), settings={"synthetic": True})
                db.add(req)
                db.flush()
                ordinal += 1
                code = doc["code"].get(st["code"]) if st["code"] else None
                amsg = m.PromptMessage(session_id=sess.id, ordinal=ordinal, role="assistant", kind="SENT", stage=sess.stage, text=st["reply"],
                                       code_artifact=code, model_request_id=req.id, parent_id=cmsg.id, created_at=when + timedelta(seconds=20))
                db.add(amsg)
                db.flush()
                cmsg.model_request_id, req.assistant_message_id = req.id, amsg.id
                cost = round((inp * pr["input_per_mtok"] + out * pr["output_per_mtok"]) / 1e6, 6)
                db.add(m.TokenLedger(session_id=sess.id, model_request_id=req.id, entry_type="RESERVE", purpose="WORKSPACE",
                                     reserved_delta=inp + 1500, reconciliation_status="reserved", usage_source=doc["usage_source"], created_at=when))
                db.add(m.TokenLedger(session_id=sess.id, model_request_id=req.id, entry_type="SETTLE", purpose="WORKSPACE",
                                     reserved_delta=-(inp + 1500), consumed_delta=inp + out, raw_usage=req.raw_usage,
                                     uncached_input_tokens=inp, output_tokens=out, processed_tokens=inp + out,
                                     usage_source=doc["usage_source"], pricing_version=pr["id"], estimated_cost=cost,
                                     reconciliation_status="synthetic", created_at=when + timedelta(seconds=20)))
                event("ai.completed", {"request_id": req.id, "message_id": amsg.id, "has_code": bool(code)}, when + timedelta(seconds=20))
                if st["apply"]:
                    snapshot(code, "GENERATED", when + timedelta(seconds=40), amsg.id)
            elif st["type"] == "note":   # the single unsent BUILD verification note: no model call, no prompt used
                ordinal += 1
                note = m.PromptMessage(session_id=sess.id, ordinal=ordinal, role="candidate", kind="DRAFT", stage="BUILD", text=st["text"],
                                       evidence={"run_id": (last_run or {}).get("id"), "failing_public": [], "code_revision": sess.code_revision}, created_at=when)
                db.add(note)
                db.flush()
                event("prompt.draft_saved", {"ordinal": ordinal}, when)
            elif st["type"] == "manual":   # DEBUG is repaired by hand
                snapshot(doc["code"][st["code"]], "MANUAL", when)
            elif st["type"] == "run":
                r = run(st["kind"], st["fails"], when)
                last_run = {"id": r.id, "fails": st["fails"]}
                if st["kind"] == "CHECK" and sess.stage == "BUILD" and not st["fails"]:
                    sess.build_frozen_snapshot_id, sess.build_passed_at = r.snapshot_id, when
                    event("build.passed", {"snapshot_id": r.snapshot_id, "run_id": r.id}, when)
            elif st["type"] == "debug_start":
                source = db.get(m.CodeSnapshot, sess.build_frozen_snapshot_id).content
                seed = zlib.crc32(c["id"].encode()) & 0x7FFFFFFF
                if doc.get("mutation"):   # the defect the platform's own planter produced when the fixture was authored
                    op, recipe, mutated, fallback = doc["mutation"]["operator"], doc["mutation"]["recipe"], doc["mutation"]["code"], "NONE"
                else:
                    op, recipe, mutated, fallback = next(mutation.candidates(source, recipes, seed))
                    assert fallback == "NONE" and ">= cutoff" in mutated, "synthetic histories assume the seeded cutoff mutation"
                sess.stage, sess.debug_state = "DEBUG", "ATTEMPTED"
                sn = snapshot(mutated, "MUTATED", when)
                db.add(m.MutationEvent(session_id=sess.id, seed=seed, operator=op, recipe=recipe, source_sha=mutation.sha(source),
                                       mutated_sha=sn.sha256, private_diff=mutation.unified(source, mutated),
                                       clean_validation={t.key: "PASS" for t in tests["DEBUG"]},
                                       mutated_validation={t.key: ("FAIL" if t.key in doc["mutated_fails"] else "PASS") for t in tests["DEBUG"]},
                                       fallback_type=fallback, public_failing_key="D1", is_synthetic=True, created_at=when))
                event("stage.changed", {"stage": "DEBUG", "revision": sn.revision, "public_failing_test": "D1"}, when)
            elif st["type"] in ("submit", "expire"):
                sess.final_snapshot_id, sess.submitted_at = sess.current_snapshot_id, when
                sess.reflection = st.get("reflection")
                event("session.submitted" if st["type"] == "submit" else "deadline.expired", {"final_snapshot_id": sess.final_snapshot_id}, when)
                run("FINAL", st["final_fails"], when + timedelta(seconds=5))
                db.flush()
                ev = scoring.select_prompt_evidence(db, sess)
                g = c["grade"]

                def excerpt(msg, pts):
                    return " ".join(msg.text.split()[:9]) if pts else ""
                out = {"prompt_quality": [], "prompt_improvement": []}
                for which in ("initial", "final"):
                    for i, (dim, _) in enumerate(scoring.PQ_DIMS):
                        out["prompt_quality"].append({"message_id": ev[which].id, "dimension": dim, "points": g[which][i],
                                                      "excerpt": excerpt(ev[which], g[which][i]), "rationale": g[f"{which}_why"][i]})
                for i, (crit, _, _) in enumerate(scoring.PI_CRITERIA):
                    out["prompt_improvement"].append({"criterion": crit, "points": g["pi"][i], "message_id": ev["final"].id,
                                                      "excerpt": excerpt(ev["final"], g["pi"][i]), "rationale": g["pi_why"][i]})
                scoring.validate_grade(out, ev)  # fixtures must satisfy the same evidence rules as any evaluator
                rows = scoring.qualitative_rows(out, ev, "synthetic_fixture", None) + scoring.test_components(db, sess)
                card = scoring.persist_card(db, sess, rows, "PROVISIONAL", cv.rubric_version,
                                            {"evaluator": "synthetic_fixture", "note": "Authored demonstration scores; not a model or human judgement."})
                card.created_at = when + timedelta(seconds=30)
                sess.status = "COMPLETED"
                event("score.ready", {"scorecard_id": card.id, "status": card.status}, when + timedelta(seconds=30))
        sess.event_seq = seq[0]
        db.flush()
        got = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == sess.id, m.Scorecard.is_current)).scalar_one().total
        print(f"    {c['id']}: derived total {got:g}")
    print(f"  seeded {len(doc['candidates'])} SYNTHETIC sessions")
    return asm


CLEAN_ASSESSMENTS = [   # (slug, title, difficulty, minutes, skills)
    ("payment-settlement", "Payment Settlement Reconciliation", "medium", 45, ["Python", "Data reconciliation", "Edge cases"]),
    ("inventory-ledger", "Inventory Ledger Reconciliation", "medium", 45, ["Python", "Data processing", "Boundaries"]),
    ("api-usage-log", "API Usage Log Analysis", "easy", 40, ["Python", "Log analysis", "Sorting"]),
]


def clean_platform(db) -> list[str]:
    """Remove every assessment, attempt and demonstration account, then create three ready assessments for the demo candidate."""
    from types import SimpleNamespace

    from .extras import add_candidates
    from .manage import purge_assessments
    from .providers import default_provider_for_new_assessment
    s = get_settings()
    log = []
    org = db.execute(select(m.Organization).where(m.Organization.name == DEMO_ORG)).scalar_one()
    log.append(f"removed {purge_assessments(db, org.id)} assessments with all their attempts")
    keep = {s.seed_admin_email.lower(), s.seed_candidate_email.lower()} | ({s.seed_evaluator_email.lower()} if s.enable_evaluator_role else set())
    # Only the platform's own demonstration accounts: customer companies, their people and the super admin are never touched.
    # A candidate who still has attempts with another company is kept.
    with_sessions = {r[0] for r in db.execute(select(m.Session.candidate_id)).all()}
    old = [u for u in db.execute(select(m.User).where(m.User.org_id == org.id)).scalars()
           if u.email not in keep and u.role != "SUPER_ADMIN" and u.id not in with_sessions]
    for u in old:
        db.execute(text("DELETE FROM auth_sessions WHERE user_id = :u"), {"u": u.id})
        for t in ("signal_labels", "blind_grades", "integrity_reviews"):   # an old reviewer's study labels go with them
            db.execute(text(f"DELETE FROM {t} WHERE user_id = :u"), {"u": u.id})
        db.execute(text("UPDATE assessments SET created_by = NULL WHERE created_by = :u"), {"u": u.id})
        db.delete(u)
    db.flush()
    log.append(f"removed {len(old)} old accounts")
    seed_core(db, validate=False, reset_passwords=True)
    db.flush()
    admin = db.execute(select(m.User).where(m.User.email == s.seed_admin_email.lower())).scalar_one()
    demo = db.execute(select(m.User).where(m.User.email == s.seed_candidate_email.lower())).scalar_one()
    provider, model, mode = default_provider_for_new_assessment()
    for slug, title, diff, minutes, skills in CLEAN_ASSESSMENTS:
        ch = db.execute(select(m.Challenge).where(m.Challenge.slug == slug)).scalar_one_or_none()
        cv = ch and next((v for v in sorted(ch.versions, key=lambda v: -v.version) if v.status == "PUBLISHED"), None)
        if cv is None:
            log.append(f"skipped {title}: no published version")
            continue
        a = m.Assessment(org_id=org.id, challenge_version_id=cv.id, title=title, provider=provider, model_id=model, mode=mode, token_budget=60000,
                         time_limit_s=minutes * 60, warn_thresholds=[0.7, 0.9], created_by=admin.id, pass_mark=60, difficulty=diff, skill_tags=skills,
                         proctoring={"enabled": False}, invite_valid_hours=168, languages=__import__("forgeiq.languages", fromlist=["x"]).supported(slug), prompt_limit=50, token_target=60000)
        db.add(a)
        db.flush()
        add_candidates(db, SimpleNamespace(user=admin), a, [{"email": demo.email, "name": demo.display_name}], False, None)
        log.append(f"created '{title}' ({mode}) and assigned {demo.email}")
    return log


def reset():
    s = get_settings()
    if not s.demo_mode:
        raise SystemExit("Refusing to reset: DEMO_MODE is not enabled.")
    with engine().connect() as c:
        has = c.execute(text("select to_regclass('public.organizations')")).scalar()
        if has:
            names = [r[0] for r in c.execute(text("select name from organizations"))]
            if any(n != DEMO_ORG for n in names):
                raise SystemExit(f"Refusing to reset: database contains non-demo organizations {names}.")
    Base.metadata.drop_all(engine())
    with engine().begin() as c:
        c.execute(text("DROP TABLE IF EXISTS alembic_version"))
    print("Demo database dropped. Run `alembic upgrade head` and then seed.")


def main(argv: list[str]):
    cmd = argv[1] if len(argv) > 1 else "all"
    if cmd == "reset":
        return reset()
    with session_scope() as db:
        org = seed_core(db)
        if cmd in ("all", "synthetic"):
            seed_synthetic(db, org)
    print("Seed complete.")


if __name__ == "__main__":
    main(sys.argv)


CURATED_ASSESSMENTS = [   # (slug, title, difficulty, minutes, skills)
    ("ticket-priority", "Support Ticket Prioritisation", "hard", 60, ["sorting", "SLA rules", "multi-key ordering"]),
    ("meeting-rooms", "Meeting Room Allocation", "hard", 60, ["scheduling", "greedy allocation", "interval boundaries"]),
    ("inventory-reservation", "Inventory Reservation", "medium", 45, ["validation", "all-or-nothing updates"]),
    ("ticket-routing", "Support Ticket Routing", "medium", 45, ["routing rules", "load balancing"]),
]
FULL_PROCTORING = {"enabled": True, "tab_switch": True, "fullscreen": True, "paste": True, "webcam": True, "microphone": True, "identity": True,
                   "max_warnings": 3, "policy": "flag"}


def curate_platform(db, keep_prefixes=("Prime Number",)) -> list[str]:
    """Keep the named assessments (plus the synthetic sample); remove every other one with all its
    attempts; then create the curated medium-to-hard assessments for the demo candidate."""
    from types import SimpleNamespace

    from .extras import add_candidates
    from .manage import purge_assessments
    from .providers import default_provider_for_new_assessment
    s = get_settings()
    org = db.execute(select(m.Organization).where(m.Organization.name == DEMO_ORG)).scalar_one()
    keep = {a.id for a in db.execute(select(m.Assessment).where(m.Assessment.org_id == org.id)).scalars()
            if a.title.startswith(tuple(keep_prefixes)) or (a.is_synthetic and a.archived_at is None)}
    log = [f"removed {purge_assessments(db, org.id, keep)} assessments with all their attempts; kept {len(keep)}"]
    admin = db.execute(select(m.User).where(m.User.email == s.seed_admin_email.lower())).scalar_one()
    demo = db.execute(select(m.User).where(m.User.email == s.seed_candidate_email.lower())).scalar_one()
    provider, model, mode = default_provider_for_new_assessment()
    for slug, title, diff, minutes, skills in CURATED_ASSESSMENTS:
        ch = db.execute(select(m.Challenge).where(m.Challenge.slug == slug)).scalar_one_or_none()
        cv = ch and next((v for v in sorted(ch.versions, key=lambda v: -v.version) if v.status == "PUBLISHED"), None)
        if cv is None:
            log.append(f"skipped {title}: problem not loaded or not validated")
            continue
        if mode != "LIVE" and slug not in __import__("forgeiq.providers", fromlist=["x"]).REPLAY_SCRIPTS:
            log.append(f"skipped {title}: needs the live AI provider")
            continue
        a = m.Assessment(org_id=org.id, challenge_version_id=cv.id, title=title, provider=provider, model_id=model, mode=mode, token_budget=60000,
                         time_limit_s=minutes * 60, warn_thresholds=[0.7, 0.9], created_by=admin.id, pass_mark=60, difficulty=diff, skill_tags=skills,
                         proctoring=dict(FULL_PROCTORING), invite_valid_hours=168,
                         languages=__import__("forgeiq.languages", fromlist=["x"]).supported(slug), prompt_limit=40, token_target=60000)
        db.add(a)
        db.flush()
        add_candidates(db, SimpleNamespace(user=admin), a, [{"email": demo.email, "name": demo.display_name}], False, None)
        log.append(f"created '{title}' ({diff}, {mode}) and assigned {demo.email}")
    return log


def make_platform(db, super_email: str | None, super_password: str | None) -> list[str]:
    """Mark the platform owner's organisation, share its problems as the HexaIQ library for every company, and create
    (or reset) the super admin. Idempotent. The password arrives in a header and is never logged or returned."""
    from . import auth
    s = get_settings()
    admin = db.execute(select(m.User).where(m.User.email == s.seed_admin_email.lower())).scalar_one_or_none()
    org = db.get(m.Organization, admin.org_id) if admin else db.execute(select(m.Organization).where(m.Organization.name == DEMO_ORG)).scalar_one()
    org.is_platform, org.status = True, "ACTIVE"
    n = 0
    for c in db.execute(select(m.Challenge).where(m.Challenge.org_id == org.id)).scalars():
        if not c.shared:
            c.shared, n = True, n + 1
    log = [f"platform organisation: {org.name}", f"{n} problems added to the shared HexaIQ library"]
    if super_email:
        email = super_email.lower().strip()
        if not super_password or len(super_password) < 10:
            return log + ["super admin NOT created: a password of at least 10 characters is required"]
        u = db.execute(select(m.User).where(m.User.email == email)).scalar_one_or_none()
        if u is not None and u.role != "SUPER_ADMIN":
            return log + [f"super admin NOT created: {email} already belongs to a {u.role} account"]
        if u is None:
            u = m.User(org_id=org.id, email=email, display_name="HexaIQ Super Admin", role="SUPER_ADMIN")
            db.add(u)
        u.password_hash, u.must_change_password = auth.hash_password(super_password), False
        log.append(f"super admin ready: {email}")
    return log
