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

    from . import cost as costmod
    from .service import prompt_usage
    summary, rubric, tests_rows, tokens, events = [], [], [], [], []
    prompts_rows, context_rows, cost_rows, debug_rows, review_rows = [], [], [], [], []
    profile = costmod.PLANNING_PROFILE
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
                        row["review_status"], prompt_usage(db, s)["used"], s.prompt_limit, row["tokens_used"], s.token_target if s.token_target else "not set",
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
        # ---- Prompt History: the candidate's ORIGINAL words (never rewritten), the reply, and what was applied
        applied = {sn.source_message_id: sn.revision for sn in db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == s.id, m.CodeSnapshot.origin == "GENERATED")).scalars()}
        n_prompt = 0
        for msg in db.execute(select(m.PromptMessage).where(m.PromptMessage.session_id == s.id).order_by(m.PromptMessage.ordinal)).scalars():
            is_prompt = msg.role == "candidate" and msg.kind == "SENT"
            n_prompt += 1 if is_prompt else 0
            kind = "Verification note (not sent, no prompt used)" if msg.kind == "DRAFT" else "Prompt" if msg.role == "candidate" else "Assistant reply"
            prompts_rows.append([u.display_name, label(s), msg.ordinal, n_prompt if is_prompt else None, kind, msg.stage, msg.text[:6000],
                                 (msg.evidence or {}).get("response_mode") if msg.role == "assistant" else "", applied.get(msg.id, ""),
                                 "; ".join((msg.evidence or {}).get("failing_public") or []) if msg.role == "candidate" else "", msg.created_at.isoformat()])
        # ---- Context Optimisation: tokenizer ESTIMATES of input size; the full-history request was never sent
        ctxs = {c.id: c for c in db.execute(select(m.ContextSnapshot).where(m.ContextSnapshot.session_id == s.id)).scalars()}
        for i, r in enumerate(sorted((r for r in reqs.values() if r.purpose == "WORKSPACE"), key=lambda r: r.requested_at), 1):
            c = ctxs.get(r.context_snapshot_id)
            if c is None:
                context_rows.append([u.display_name, label(s), i, r.state, None, None, None, None, None, None, "", r.response_mode or "", "No stored context (authored synthetic history)"])
                continue
            avoided = c.full_history_estimate - c.optimized_estimate
            context_rows.append([u.display_name, label(s), i, r.state, c.full_history_estimate, c.optimized_estimate, avoided,
                                 round(100 * avoided / c.full_history_estimate, 1) if c.full_history_estimate else 0.0, len(c.retained_message_ids),
                                 len(c.omitted_message_ids), c.packer_version, r.response_mode or (c.compact_state or {}).get("response_mode") or "", c.counting_method])
        # ---- Cost Analytics: CALCULATED from recorded token counts with the planning profile (decimal arithmetic)
        settled = db.execute(select(m.TokenLedger).where(m.TokenLedger.session_id == s.id, m.TokenLedger.entry_type == "SETTLE")).scalars().all()
        cst = lambda es: sum((costmod.token_cost(e.uncached_input_tokens, e.output_tokens, e.cache_read_input_tokens, e.cache_write_input_tokens, profile) for e in es), costmod.D(0))
        ws_e, int_e = [e for e in settled if e.purpose == "WORKSPACE"], [e for e in settled if e.purpose != "WORKSPACE"]
        provenance = {"SYNTHETIC": "SYNTHETIC fixture", "REPLAY": "ESTIMATED (replay)", "TEST": "TEST fixture"}.get(s.mode, "MEASURED usage" if all(e.usage_source == "provider_final" for e in settled) else "PARTLY ESTIMATED")
        cost_rows.append([u.display_name, label(s), len(ws_e), sum(e.uncached_input_tokens for e in ws_e), sum(e.cache_read_input_tokens for e in ws_e),
                          sum(e.cache_write_input_tokens for e in ws_e), sum(e.output_tokens for e in ws_e), float(cst(ws_e).quantize(costmod.D("0.0001"))),
                          float(cst(int_e).quantize(costmod.D("0.0001"))), float(cst(settled).quantize(costmod.D("0.0001"))), "INR", profile["id"], provenance,
                          sum(1 for e in settled if e.usage_source == "unknown_estimated")])
        # ---- Debugging Evidence: validated injection + manual repair trail (the private diff stays in the review screen)
        mut = db.execute(select(m.MutationEvent).where(m.MutationEvent.session_id == s.id)).scalar_one_or_none()
        manual = db.execute(select(m.CodeSnapshot).where(m.CodeSnapshot.session_id == s.id, m.CodeSnapshot.origin == "MANUAL").order_by(m.CodeSnapshot.revision)).scalars().all()
        final_run = db.execute(select(m.ExecutionRun).where(m.ExecutionRun.session_id == s.id, m.ExecutionRun.kind == "FINAL")).scalar_one_or_none()
        vsum = lambda d: "; ".join(f"{k}={v}" for k, v in sorted((d or {}).items()))
        debug_rows.append([u.display_name, label(s), s.debug_state, mut.operator if mut else "", mut.seed if mut else None, (mut.source_sha[:12] if mut else ""),
                           (mut.mutated_sha[:12] if mut else ""), (mut.public_failing_key if mut else ""), vsum(mut.clean_validation if mut else None),
                           vsum(mut.mutated_validation if mut else None), (mut.fallback_type if mut else ""), len(manual),
                           "; ".join(f"rev {x.revision} {x.sha256[:12]}" for x in manual),
                           (f"{final_run.passed_count} of {final_run.total_count}" if final_run and final_run.suite == "DEBUG" else "not reached"),
                           s.interruption_note or ""])
        # ---- Evaluator Review: every scorecard version and every adjusted criterion
        for cd in db.execute(select(m.Scorecard).where(m.Scorecard.session_id == s.id).order_by(m.Scorecard.version)).scalars():
            meta = cd.evaluator_meta or {}
            adj = [c for c in cd.criteria if c.original_points is not None]
            review_rows.append([u.display_name, label(s), cd.version, cd.status, "yes" if cd.is_current else "no", float(cd.total), str(meta.get("evaluator") or meta.get("reviewer") or ""),
                                str(meta.get("comment") or meta.get("note") or "")[:1000], len(adj),
                                "; ".join(f"{c.dimension}: {c.original_points:g} -> {c.points:g}" for c in adj), cd.created_at.isoformat()])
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
            "Test Cases (30)", "Debug Test Cases (20)", "Total (100)", "Review status", "Prompts used", "Prompt allowance", "Tokens used", "Advisory token target",
            "Input tokens", "Output tokens", "Estimated cost", "Pricing version", "Outcome"], summary)
    _sheet(wb, "Assessment Scores",
           ["Candidate", "Data source", "Component", "Dimension", "Points", "Max", "State", "Scored by", "Rationale", "Evidence IDs",
            "Evidence excerpt", "Original points (if adjusted)", "Scorecard status", "Scorecard version"], rubric,
           [16, 12, 22, 34, 8, 6, 26, 20, 70, 34, 50, 14, 16, 10])
    _sheet(wb, "Prompt History",
           ["Candidate", "Data source", "Message #", "Prompt #", "Type", "Stage", "Text (original, unedited)", "Response mode", "Applied as revision",
            "Failing public tests at the time", "Timestamp (UTC)"], prompts_rows, [16, 12, 10, 9, 30, 8, 90, 18, 12, 22, 26])
    _sheet(wb, "Prompt and Token Usage",
           ["Candidate", "Data source", "Request", "Ledger entry", "Purpose", "Provider", "Model", "Reserved Δ", "Consumed Δ",
            "Uncached input", "Cache write input", "Cache read input", "Output", "Processed tokens", "Usage source",
            "Estimate / final status", "Pricing version", "Estimated cost", "Reason", "Timestamp (UTC)"], tokens)
    _sheet(wb, "Context Optimisation",
           ["Candidate", "Data source", "Prompt #", "Request state", "Full-history input (estimate)", "Optimised input (estimate)", "Input avoided (estimate)",
            "Reduction %", "Messages retained", "Messages removed", "Packer version", "Response mode", "Counting method"], context_rows)
    _sheet(wb, "Cost Analytics",
           ["Candidate", "Data source", "Candidate AI requests", "Uncached input tokens", "Cache-read tokens", "Cache-write tokens", "Output tokens",
            "Candidate AI cost", "Internal grading cost", "Total AI cost", "Currency", "Pricing profile", "Provenance", "Requests with unknown usage"], cost_rows)
    _sheet(wb, "Test Execution Results",
           ["Candidate", "Data source", "Run kind", "Suite", "Test ID", "Visibility", "Weight", "Result", "Code hash", "Infrastructure status"], tests_rows)
    _sheet(wb, "Debugging Evidence",
           ["Candidate", "Data source", "Debug state", "Mutation operator", "Seed", "Frozen BUILD code hash", "Mutated code hash", "Public failing test",
            "Validation before mutation", "Validation after mutation", "Substitute exercise used", "Manual revisions", "Manual revision hashes",
            "Final DEBUG tests passed", "Technical review note"], debug_rows, [16, 12, 14, 16, 12, 18, 18, 12, 40, 40, 14, 10, 40, 14, 40])
    _sheet(wb, "Evaluator Review",
           ["Candidate", "Data source", "Scorecard version", "Status", "Current", "Total (100)", "Scored / reviewed by", "Comment", "Adjusted criteria",
            "Adjustments (original -> final)", "Timestamp (UTC)"], review_rows, [16, 12, 10, 18, 8, 10, 24, 50, 10, 60, 26])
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
    readme += [
        ["Candidate allowance", "A PROMPT COUNT (see Prompts used / Prompt allowance). One accepted request = one prompt, whatever its size. The token target is ADVISORY: it never blocks, never uses prompts and never changes a score."],
        ["Sheet: Prompt History", "Every candidate prompt exactly as typed, the verification note, each assistant reply and which reply was applied. Assistant text is never scored."],
        ["Sheet: Context Optimisation", "Tokenizer ESTIMATES of request input size with and without context reduction. The full-history request was never sent. Zero or negative reduction is shown as-is. No cache hit or monetary saving is claimed."],
        ["Sheet: Cost Analytics", f"CALCULATED with decimal arithmetic from recorded tokens using {profile['id']}: INR {profile['input_per_mtok']} per million input tokens, INR {profile['output_per_mtok']} per million output tokens. {profile['note']} Not a provider invoice."],
        ["Provenance labels", "MEASURED usage = reported by the live provider; ESTIMATED (replay) = replay responses with estimated tokens; SYNTHETIC fixture = authored demonstration data; unknown usage = provider returned none, figure is an estimate."],
        ["Sheet: Debugging Evidence", "The defect is a validated, seeded operator mutation of the candidate's own passing code. 'Substitute exercise used' must read NONE for Python. The private diff is not exported."],
        ["Sheet: Evaluator Review", "One row per scorecard version; adjustments list original and final points with the reviewer's comment."],
    ]
    ws = _sheet(wb, "Data Dictionary", ["Item", "Description"], readme, [28, 120])
    for row in ws.iter_rows(min_row=2):
        row[1].alignment = Alignment(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
