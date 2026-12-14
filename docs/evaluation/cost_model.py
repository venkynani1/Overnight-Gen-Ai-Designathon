"""Cost model for one 1-hour vibe-coding assessment with 600 concurrent students. Every price has a source line;
every figure in the deck comes from this file."""
import json
USD_INR = 95.0
N = 600
# --- workload per student (assumptions, stated in the deck) ---
PROMPTS_AVG, PROMPTS_CAP = 20, 40
EXECS = 25                     # 20 public test runs + 2 official checks + 3 debug runs
EXEC_CPU_S = 2.0               # active CPU per execution (measured locally: public suite 0.5-1.8 s wall)
API_REQ = 470                  # heartbeats 180, stills 65, autosaves ~120, runs+polls ~60, prompts 20, other ~25
API_CPU_MS = 15
STILLS = 65; STILL_KB = 12     # 60 periodic + ~5 event stills, 320 px JPEG q0.6
# --- prices ---
AI_PROMPT_INR = 0.064          # measured live, Claude Haiku 5.5 via AICredits (27 prompts)
AI_SCORE_INR = 0.065           # scoring call (₹0.05-0.08 measured)
SBX_CPU_H, SBX_GB_H, SBX_CREATE = 0.128, 0.0212, 0.60 / 1e6   # Vercel Sandbox (iad1), memory billed ≥1 min
FN_CPU_H, FN_GB_H, FN_INV = 0.128, 0.0106, 0.60 / 1e6         # Vercel Fluid compute
R2_GB_MO, R2_CLASS_A = 0.015, 4.50 / 1e6
E2B_VCPU_S, E2B_GIB_S = 0.000014, 0.0000045
HZ_CCX33_H = 0.2233            # Hetzner CCX33 8 dedicated vCPU / 32 GB (fsn1, checked Jul 2026)
HZ_CCX23_H = HZ_CCX33_H / 2    # assumption: same per-vCPU rate
SUPA_MEDIUM_H = 0.0822

def inr(usd): return usd * USD_INR

ai = PROMPTS_AVG * AI_PROMPT_INR + 3 * AI_SCORE_INR          # 2 scoring calls + 1 debug preparation
ai_cap = PROMPTS_CAP * AI_PROMPT_INR + 3 * AI_SCORE_INR

def vercel_exec(vcpu, gb):
    mem = gb * (1 / 60) * SBX_GB_H          # 1-minute minimum
    cpu = EXEC_CPU_S / 3600 * SBX_CPU_H
    return mem + cpu + SBX_CREATE
exec_default, exec_small = vercel_exec(2, 4), vercel_exec(1, 2)

fn = API_REQ * API_CPU_MS / 1000 / 3600 * FN_CPU_H + API_REQ * FN_INV + (10 * 2 * 1 * FN_GB_H) / N   # ~10 instances x 2 GB for the hour
stills = STILLS * STILL_KB / 1024 / 1024 * 3 * R2_GB_MO + STILLS * R2_CLASS_A    # 90-day retention = 3 GB-months
db_event = 3 * SUPA_MEDIUM_H / N                                                   # Medium compute for 3 hours on exam day

A = {"ai": ai, "exec": inr(EXECS * exec_default), "functions": inr(fn), "stills": inr(stills), "db": inr(db_event)}
A_opt = dict(A, exec=inr(EXECS * exec_small))
e2b_exec = 10 * (2 * E2B_VCPU_S + 2 * E2B_GIB_S)          # 2 vCPU / 2 GiB for ~10 s, per-second billing
C = dict(A, exec=inr(EXECS * e2b_exec))
hz_event = (5 * HZ_CCX33_H + 2 * HZ_CCX23_H) * 3   # 4 runner CCX33 (32 vCPU) + 1 DB CCX33 + 2 app CCX23, 3 hours
B = {"ai": ai, "exec+app+db": inr(hz_event) / N, "stills": inr(stills)}

peak_exec_rate = N * EXECS / 3600 * 3
out = {
  "per_student": {k: {kk: round(vv, 3) for kk, vv in d.items()} | {"total": round(sum(d.values()), 2)} for k, d in
                   {"A_vercel_default": A, "A_vercel_1vcpu": A_opt, "B_hetzner_judge0_event": B, "C_e2b": C}.items()},
  "per_assessment_inr": {k: round(sum(d.values()) * N) for k, d in {"A_vercel_default": A, "A_vercel_1vcpu": A_opt, "B_hetzner_judge0_event": B, "C_e2b": C}.items()},
  "ai_per_student_avg": round(ai, 2), "ai_per_student_cap40": round(ai_cap, 2),
  "per_execution_inr": {"vercel_2vcpu_4gb": round(inr(exec_default), 4), "vercel_1vcpu_2gb": round(inr(exec_small), 4), "e2b_2vcpu_10s": round(inr(e2b_exec), 4)},
  "executions_per_assessment": N * EXECS, "peak_exec_per_s": round(peak_exec_rate, 1),
  "peak_concurrent_execs_10s": round(peak_exec_rate * 10), "peak_vcpu_needed": round(peak_exec_rate * EXEC_CPU_S * 1.5),
  "stills_mb_per_assessment": round(N * STILLS * STILL_KB / 1024), "upload_kbps_per_student": round(STILLS * STILL_KB * 8 / 3600, 2),
  "hetzner_event_usd": round(hz_event, 2),
  "hetzner_monthly_always_on_usd": round((5 * HZ_CCX33_H + 2 * HZ_CCX23_H) * 730 + 7, 0),
  "e2b_fixed_monthly_usd": 150 + 500,
}
print(json.dumps(out, indent=1, ensure_ascii=False))
import os
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cost.json"), "w"), indent=1)
