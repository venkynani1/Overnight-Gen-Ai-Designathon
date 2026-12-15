"""Line-item cost of one 600-candidate, 1-hour assessment: today's stack and production on AWS Mumbai.
Running cost only (no platform price or margin). ₹95 per USD, prices before GST.
Sources: cost_model.py (measured AI, Vercel Sandbox, R2, Supabase), vendor pages checked 16 Dec 2026:
EKS $0.10/cluster-h; EC2 ap-south-1 on-demand m7i.xlarge $0.2121/h, m7i.2xlarge $0.4242/h;
RDS PostgreSQL db.m7g.xlarge Mumbai ~$350/month single-AZ; Supabase Pro $25 incl. $10 compute credit, Medium $0.0822/h;
Cloudflare TURN $0.05/GB after 1,000 GB free per month. Items marked est. are estimates, not price-list figures."""
import json, os
INR = 95.0
N = 600
H = 730
EXAM_HOURS = 3  # scale up 1 h before, 1 h exam, 1 h after

# ---------- per assessment (variable), today ----------
today_var = [
    # item, what it pays for, basis, ₹
    ("AI assistant answers", "Candidates' prompts to the coding assistant (Claude Haiku 5.5 via AICredits)",
     "20 prompts × 600 × ₹0.064 (measured)", 20 * N * 0.064),
    ("AI scoring and debug prep", "Scoring each candidate's prompts and preparing the debug round",
     "3 calls × 600 × ₹0.065 (measured)", 3 * N * 0.065),
    ("Code runs", "Isolated sandboxes that run candidates' code and tests (Vercel Sandbox, 2 vCPU)",
     "15,000 runs × ₹0.141", 15000 * 0.1411),
    ("App servers", "API requests: heartbeats, autosave, proctoring events (Vercel functions)",
     "470 requests × 600", 0.084 * N),
    ("Database on exam day", "Upgrading Supabase to Medium for the 3 exam hours",
     "3 h × $0.0822", EXAM_HOURS * 0.0822 * INR),
    ("Proctoring stills", "Storing about 65 small photos per candidate for 90 days (Cloudflare R2)",
     "457 MB × 3 months", 0.031 * N),
    ("Phone check-in photos and clips", "ID and 5 room photos per candidate, flagged-moment clips (R2)",
     "about 0.5 GB × 3 months (est.)", 0.5 * 3 * 0.015 * INR + 7 * N * 4.5e-6 * INR),
    ("Live video checks", "Relay for two-way proctor video (Cloudflare TURN)",
     "inside the free 1,000 GB a month", 0.0),
    ("Email", "Invitations and results (Gmail SMTP)", "free", 0.0),
]
today_fixed = [
    ("Vercel Pro", "Hosting for the web app and API, 1 seat", 20 * INR),
    ("Supabase Pro", "Postgres database (includes the Micro compute credit)", 25 * INR),
    ("Cloudflare R2, TURN", "Inside free tiers at pilot volume", 0.0),
    ("AICredits", "Prepaid; billed per use above", 0.0),
]

# ---------- production on AWS Mumbai ----------
prod_fixed = [
    ("Kubernetes control plane", "Amazon EKS cluster", "$0.10/h × 730", 0.10 * H),
    ("App nodes (always on)", "Web, API and worker pods on 2 × m7i.xlarge across 2 zones", "2 × $0.2121/h × 730", 2 * 0.2121 * H),
    ("Runner node (always on)", "1 × m7i.2xlarge for practice tests between assessments", "$0.4242/h × 730", 0.4242 * H),
    ("Database", "RDS PostgreSQL db.m7g.xlarge (4 vCPU, 16 GB), Multi-AZ standby", "2 × ~$350/month", 700.0),
    ("Database storage and backups", "100 GB disk, 7-day backups (est.)", "est.", 30.0),
    ("Redis", "ElastiCache, 2 small nodes for the job queue (est.)", "est.", 200.0),
    ("Network", "Load balancer, NAT gateways, data transfer (est.)", "est.", 150.0),
    ("Monitoring and logs", "CloudWatch logs, metrics, alarms (est.)", "est.", 100.0),
    ("Registry, secrets, keys", "ECR images, Secrets Manager, KMS (est.)", "est.", 15.0),
]
prod_var = [
    ("AI assistant, scoring, debug prep", "Same calls as today, billed to Hexaware's own Azure OpenAI / Bedrock key",
     "same token use as today (price per model may differ)", 20 * N * 0.064 + 3 * N * 0.065),
    ("Runner scale-out", "Up to 40 runner pods: 10 × m7i.2xlarge for 3 h", "10 × $0.4242 × 3 h", 10 * 0.4242 * EXAM_HOURS * INR),
    ("App scale-out", "API to 12 pods, workers to 10: 3 × m7i.2xlarge for 3 h", "3 × $0.4242 × 3 h", 3 * 0.4242 * EXAM_HOURS * INR),
    ("Evidence storage", "Stills, phone photos, clips in S3 for 90 days (est.)", "about 1 GB", 20.0),
    ("Email", "Invitations, reminders, results through SES (est.)", "about 1,800 emails", 17.0),
    ("Live video checks", "Cloudflare TURN", "inside the free tier", 0.0),
]

def tot(rows, idx=-1): return sum(r[idx] for r in rows)
tv, tf = tot(today_var), tot(today_fixed)
pv, pf_usd = tot(prod_var), tot(prod_fixed)
pf = pf_usd * INR
per_month = {}
for k in (1, 4, 10, 20):
    per_month[k] = {"today_per_assessment": round(tv + tf / k), "today_per_candidate": round((tv + tf / k) / N, 2),
                    "prod_per_assessment": round(pv + pf / k), "prod_per_candidate": round((pv + pf / k) / N, 2)}
out = {
    "today_variable": [(a, b, c, round(d)) for a, b, c, d in today_var], "today_variable_total": round(tv),
    "today_per_candidate": round(tv / N, 2),
    "today_fixed_monthly": [(a, b, round(c)) for a, b, c in today_fixed], "today_fixed_total": round(tf),
    "prod_fixed_monthly_usd": [(a, b, c, round(d)) for a, b, c, d in prod_fixed], "prod_fixed_total_usd": round(pf_usd),
    "prod_fixed_total_inr": round(pf),
    "prod_variable": [(a, b, c, round(d)) for a, b, c, d in prod_var], "prod_variable_total": round(pv),
    "prod_per_candidate_variable": round(pv / N, 2),
    "by_assessments_per_month": per_month,
}
print(json.dumps(out, indent=1, ensure_ascii=False))
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cost_breakdown.json"), "w"), indent=1, ensure_ascii=False)

# ---------- production, pay-as-you-go on AWS Mumbai (ECS on Fargate, Aurora Serverless v2) ----------
# Fargate US East: $0.000011244/vCPU-s ($0.0405/h), $0.000001235/GB-s ($0.0044/h); Mumbai assumed +10% (est.).
FG_VCPU_H, FG_GB_H = 0.0445, 0.0049
ACU_H = 0.14            # Aurora Serverless v2 per ACU-hour, Mumbai (est.)
def fg(vcpu, gb, hours): return (vcpu * FG_VCPU_H + gb * FG_GB_H) * hours * INR
payg_drive = [  # one 600-candidate drive, 3-hour window
    ("AI (prompts, scoring, debug prep)", "Same calls as today, on Hexaware's Azure OpenAI or Bedrock key", "measured token use", 20 * N * 0.064 + 3 * N * 0.065),
    ("Code runs", "Runner containers: 40 tasks × 2 vCPU, 4 GB for 3 h (Fargate)", "240 vCPU-h + 480 GB-h", fg(80, 160, EXAM_HOURS)),
    ("App servers", "API 12, workers 10, web 8 containers for 3 h (Fargate)", "57 vCPU-h + 114 GB-h", fg(19, 38, EXAM_HOURS)),
    ("Database (usage)", "Aurora Serverless v2 awake at about 8 ACU for 3 h", "24 ACU-h (est. price)", 8 * EXAM_HOURS * ACU_H * INR),
    ("Storage and email", "Evidence in S3 for 90 days; about 1,800 emails through SES", "est.", 37.0),
]
payg_fixed_usd = [  # billed every month even with no tests
    ("Always-on app container", "0.5 vCPU, 1 GB so admins can sign in between tests", (0.5 * FG_VCPU_H + 1 * FG_GB_H) * H),
    ("Load balancer", "Application Load Balancer, hourly (est.)", 20.0),
    ("Database storage and backups", "About 50 GB, 7-day backups (est.)", 15.0),
    ("Evidence file storage", "S3, about 20 GB (est.)", 2.0),
    ("Logs and alarms", "CloudWatch (est.)", 15.0),
    ("Secrets, keys, images", "Secrets Manager, KMS, ECR (est.)", 5.0),
]
payg_spread_extra = [  # same 600 spread over 22 working days, 8 h a day (176 h)
    ("Code runs", "1 runner container (2 vCPU, 4 GB) awake 176 h", fg(2, 4, 176)),
    ("Database (usage)", "Aurora awake about 0.5 ACU for 176 h", 0.5 * 176 * ACU_H * INR),
    ("App servers", "1 extra API container (0.5 vCPU, 1 GB) for 176 h", fg(0.5, 1, 176)),
]
pdv = sum(r[3] for r in payg_drive)
pfx = sum(r[2] for r in payg_fixed_usd) * INR
spread_var = payg_drive[0][3] + payg_drive[4][3] + sum(r[2] for r in payg_spread_extra)
today_items = {  # grouped like the production rows
    "AI (prompts, scoring, debug prep)": today_var[0][3] + today_var[1][3], "Code runs": today_var[2][3],
    "App servers": today_var[3][3], "Database (usage)": today_var[4][3], "Storage and email": today_var[5][3] + today_var[6][3] + today_var[8][3],
}
comparison = []
for name, _, _, v in payg_drive:
    t = today_items[name]
    comparison.append([name, round(t / N, 2), round(t), round(v / N, 2), round(v)])
comparison.append(["Usage subtotal", round(tv / N, 2), round(tv), round(pdv / N, 2), round(pdv)])
comparison.append(["Monthly fixed, shared across 600", round(tf / N, 2), round(tf), round(pfx / N, 2), round(pfx)])
comparison.append(["Total", round((tv + tf) / N, 2), round(tv + tf), round((pdv + pfx) / N, 2), round(pdv + pfx)])
payg = {
    "drive_items": [(a, b, c, round(d)) for a, b, c, d in payg_drive], "drive_usage_total": round(pdv),
    "fixed_items_usd": [(a, b, round(c, 1)) for a, b, c in payg_fixed_usd], "fixed_total_usd": round(sum(r[2] for r in payg_fixed_usd), 1), "fixed_total_inr": round(pfx),
    "spread_extra": [(a, b, round(c)) for a, b, c in payg_spread_extra], "spread_usage_total": round(spread_var),
    "drive_total_600": round(pdv + pfx), "drive_per_candidate": round((pdv + pfx) / N, 2),
    "spread_total_600": round(spread_var + pfx), "spread_per_candidate": round((spread_var + pfx) / N, 2),
    "always_on_total_600": round(pv + pf), "always_on_per_candidate": round((pv + pf) / N, 2),
    "comparison_600_per_month": comparison,
}
out["payg"] = payg
print(json.dumps(payg, indent=1, ensure_ascii=False))
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cost_breakdown.json"), "w"), indent=1, ensure_ascii=False)
