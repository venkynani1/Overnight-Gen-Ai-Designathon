"""Genuine .xlsx export (openpyxl). Values are read from persisted scorecards and ledgers."""
from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from . import models as m
from .service import utcnow

FORMULA_CHARS = ("=", "+", "-", "@", "\t", "\r")
HEAD_FILL = PatternFill("solid", fgColor="0F172A")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def safe(v):
    """Neutralise spreadsheet-formula injection for user-controlled strings."""
    if isinstance(v, str):
        if v.startswith(FORMULA_CHARS):
            v = "'" + v
        return v[:32000]
    return v


def _sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], widths: list[int] | None = None):
    ws = wb.create_sheet(title)
    ws.append(headers)
    for c in ws[1]:
        c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([safe(v) for v in r])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(1, len(rows) + 1)}"
    for i, h in enumerate(headers, 1):
        w = widths[i - 1] if widths else max(12, min(60, max([len(str(h))] + [len(str(r[i - 1])) for r in rows if r[i - 1] is not None]) + 2))
        ws.column_dimensions[get_column_letter(i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            if isinstance(c.value, str) and len(c.value) > 60:
                c.alignment = Alignment(wrap_text=True, vertical="top")
            elif isinstance(c.value, float):
                c.number_format = "0.00"
    return ws


def build_workbook(db, assessment: m.Assessment) -> bytes:
    from .api import _session_row  # persisted-source row builder shared with the dashboard
    cv = db.get(m.ChallengeVersion, assessment.challenge_version_id)
    sessions = db.execute(select(m.Session).where(m.Session.assessment_id == assessment.id).order_by(m.Session.created_at)).scalars().all()
    users = {s.id: db.get(m.User, s.candidate_id) for s in sessions}
    wb = Workbook()
    wb.remove(wb.active)
    label = lambda s: "SYNTHETIC" if s.mode == "SYNTHETIC" else s.mode

    summary, rubric, tests_rows, tokens, events = [], [], [], [], []
    tcs = {t.id: t for t in cv.tests}
    for s in sorted(sessions, key=lambda s: users[s.id].display_name):
        u = users[s.id]
        row = _session_row(db, s)
        sc = row["scores"]
        outcome = ("Not scored" if row["total"] is None else "Build incomplete" if not s.build_frozen_snapshot_id else
                   "Debug not reached" if s.debug_state != "ATTEMPTED" else "Build passed; debug fully repaired" if sc["DEBUG_TEST_CASES"] == 20
                   else "Build passed; debug partially repaired")
        summary.append([u.display_name, label(s), assessment.title, f"{cv.challenge.slug} v{cv.version}", s.stage, s.status,
                        sc["PROMPT_QUALITY"], sc["PROMPT_IMPROVEMENT"], sc["TEST_CASES"], sc["DEBUG_TEST_CASES"], row["total"],
                        row["review_status"], s.token_budget, row["tokens_used"], row["tokens_reserved"], row["ai_calls"],
                        row["input_tokens"], row["output_tokens"],
                        row["estimated_cost"] if row["estimated_cost"] is not None else "Cost unavailable",
                        row["pricing_version"] or "", outcome])
        card = db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id, m.Scorecard.is_current)).scalar_one_or_none()
        if card:
            for c in card.criteria:
                ids = "; ".join(f"{e.get('type')}:{str(e.get('id'))[:8]}" for e in (c.evidence or []))
                excerpt = " | ".join(e.get("excerpt", "") for e in (c.evidence or []) if e.get("excerpt"))
                rubric.append([u.display_name, label(s), c.component, c.dimension, float(c.points), float(c.max_points), c.state_label,
                               c.source, c.rationale, ids, excerpt, c.original_points, card.status, card.version])
        for run in db.execute(select(m.ExecutionRun).where(m.ExecutionRun.session_id == s.id,
                                                           m.ExecutionRun.kind.in_(["CHECK", "FINAL"])).order_by(m.ExecutionRun.created_at)).scalars():
            if run.status != "COMPLETED":
                tests_rows.append([u.display_name, label(s), run.kind, run.suite, "", "", None, "", run.code_sha[:12], run.status])
            for r in sorted(run.results, key=lambda r: tcs[r.test_case_id].ordinal):
                t = tcs[r.test_case_id]
                # identifiers and outcomes only: private test inputs/expected values are NOT exported
                tests_rows.append([u.display_name, label(s), run.kind, run.suite, t.key, t.visibility, float(t.weight), r.outcome,
                                   run.code_sha[:12], "ok"])
        reqs = {r.id: r for r in db.execute(select(m.ModelRequest).where(m.ModelRequest.session_id == s.id)).scalars()}
        for e in db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id == s.id).order_by(m.TokenLedger.created_at)).scalars():
            r = reqs.get(e.model_request_id)
            tokens.append([u.display_name, label(s), (e.model_request_id or "")[:8], e.entry_type, e.purpose, r.provider if r else "",
                           r.model if r else "", e.reserved_delta, e.consumed_delta, e.uncached_input_tokens, e.cache_write_input_tokens,
                           e.cache_read_input_tokens, e.output_tokens, e.processed_tokens, e.usage_source, e.reconciliation_status,
                           e.pricing_version or "", e.estimated_cost if e.estimated_cost is not None else "", e.reason or "",
                           e.created_at.isoformat()])
        for ev in db.execute(select(m.SessionEvent).where(m.SessionEvent.session_id == s.id,
                                                          m.SessionEvent.type.not_in(["ai.delta", "budget.updated"])).order_by(m.SessionEvent.seq)).scalars():
            refs = "; ".join(f"{k}={str(v)[:12]}" for k, v in (ev.payload or {}).items() if k.endswith("_id") or k in ("revision", "kind", "stage"))
            events.append([u.display_name, label(s), ev.seq, ev.created_at.isoformat(), ev.type, refs, "session"])
        for ie in db.execute(select(m.IntegrityEvent).where(m.IntegrityEvent.session_id == s.id).order_by(m.IntegrityEvent.created_at)).scalars():
            events.append([u.display_name, label(s), None, ie.created_at.isoformat(), ie.type,
                           "; ".join(f"{k}={str(v)[:20]}" for k, v in (ie.meta or {}).items() if k != "reason"), "integrity (review signal only)"])

    _sheet(wb, "Candidate Summary",
           ["Candidate", "Data source", "Assessment", "Task version", "Stage", "Status", "Prompt Quality (40)", "Prompt Improvement (10)",
            "Test Cases (30)", "Debug Test Cases (20)", "Total (100)", "Review status", "Token budget", "Tokens used", "Tokens reserved",
            "AI calls", "Input tokens", "Output tokens", "Estimated cost", "Pricing version", "Outcome"], summary)
    _sheet(wb, "Rubric Evidence",
           ["Candidate", "Data source", "Component", "Dimension", "Points", "Max", "State", "Scored by", "Rationale", "Evidence IDs",
            "Evidence excerpt", "Original points (if adjusted)", "Scorecard status", "Scorecard version"], rubric,
           [16, 12, 22, 34, 8, 6, 26, 20, 70, 34, 50, 14, 16, 10])
    _sheet(wb, "Test Results",
           ["Candidate", "Data source", "Run kind", "Suite", "Test ID", "Visibility", "Weight", "Result", "Code hash", "Infrastructure status"], tests_rows)
    _sheet(wb, "Token Usage",
           ["Candidate", "Data source", "Request", "Ledger entry", "Purpose", "Provider", "Model", "Reserved Δ", "Consumed Δ",
            "Uncached input", "Cache write input", "Cache read input", "Output", "Processed tokens", "Usage source",
            "Estimate / final status", "Pricing version", "Estimated cost", "Reason", "Timestamp (UTC)"], tokens)
    _sheet(wb, "Session Events", ["Candidate", "Data source", "Seq", "Timestamp (UTC)", "Event type", "Evidence references", "Log"], events)
    pricing = db.execute(select(m.PricingVersion).where(m.PricingVersion.provider == assessment.provider,
                                                        m.PricingVersion.model == assessment.model_id)).scalars().first()
    readme = [
        ["Export timestamp (UTC)", utcnow().isoformat()],
        ["Assessment", assessment.title],
        ["Data source", "SYNTHETIC demonstration fixtures — not measured hiring data or measured provider calls." if assessment.is_synthetic
         else f"{assessment.mode} sessions."],
        ["Scoring formula", "Total = Prompt Quality (0-40) + Prompt Improvement (0-10) + Test Cases (0-30) + Debug Test Cases (0-20)."],
        ["Test Cases", "T = 30 x sum(weights of passed official BUILD tests) / sum(weights of all official BUILD tests). Frozen at 30 on build-to-debug transition."],
        ["Debug Test Cases", "D = 20 x sum(weights of passed official DEBUG tests) / sum(weights of all official DEBUG tests), on the frozen final debug snapshot."],
        ["Prompt Quality", "Four dimensions x 10 (anchors 0/2/5/8/10). Initial substantive build prompt and final evidence-linked refinement are scored and averaged per dimension."],
        ["Prompt Improvement", "Identify failure 0-3, address cause 0-3, focused change 0-2, verification check 0-2."],
        ["Not part of the score", "Token usage, cost, integrity signals and reflections are separate analytics and never change the total."],
        ["Token definition", "processed_tokens = input_tokens + cache_creation_input_tokens + cache_read_input_tokens + output_tokens for workspace AI requests (purpose WORKSPACE). Grading/validation calls are purpose GRADING/VALIDATION and are not charged to candidates."],
        ["Ledger", "Append-only. Tokens used = sum(Consumed Δ); reserved = sum(Reserved Δ); available = max(0, budget - used - reserved)."],
        ["Usage source", "provider_final = authoritative provider usage; replay_estimate = estimated (scripted replay assistant); synthetic_fixture = authored demo data."],
        ["Estimated cost", (f"Pricing version {pricing.id} ({pricing.currency}, dated {pricing.effective_date}). {pricing.note}" if pricing
                            else "Cost unavailable: no pricing table is configured for this provider/model. Not zero.") + " Estimates are not invoices."],
        ["Test Results sheet", "Test identifiers and outcomes only. Hidden test inputs and expected values are not exported."],
        ["Integrity events", "Review signals only; never automatic penalties."],
        ["Rounding", "Full precision is kept internally; values are rounded to 2 decimals for presentation."],
    ]
    ws = _sheet(wb, "Read Me", ["Item", "Description"], readme, [28, 120])
    for row in ws.iter_rows(min_row=2):
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
