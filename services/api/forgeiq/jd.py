"""Job description import for the AI assessment builder.

The admin uploads a job description (PDF, Word .docx or text) or pastes it. The text is read here, then the AI (or, in
demo environments, a keyword reader) extracts the role, seniority, skills and languages and proposes problem scenarios
that test the work the job really involves. The builder chat then asks how many problems, the level of each and the
total time, using this analysis. The document itself is not stored: only the short analysis travels with the chat.
"""
from __future__ import annotations

import base64
import io
import re
import zipfile

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .auth import Ctx, role
from .db import get_db
from .service import DomainError

router = APIRouter()

MAX_BYTES = 3 * 1024 * 1024
MAX_CHARS = 20000


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            reader.decrypt("")
        return "\n".join((p.extract_text() or "") for p in reader.pages[:30])
    except Exception as e:   # noqa: BLE001 - any unreadable PDF is the same answer for the admin
        raise DomainError(422, "unreadable", f"This PDF could not be read ({type(e).__name__}). Paste the text instead.") from e


def docx_text(data: bytes) -> str:
    """Word .docx: the paragraphs of word/document.xml, without an XML library."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
    except (zipfile.BadZipFile, KeyError) as e:
        raise DomainError(422, "unreadable", "This Word file could not be read. Save it as .docx or PDF, or paste the text.") from e
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return re.sub(r"&amp;", "&", re.sub(r"&lt;", "<", re.sub(r"&gt;", ">", re.sub(r"&quot;", '"', re.sub(r"&apos;", "'", text)))))


def read_document(filename: str, data: bytes) -> str:
    name = filename.lower()
    if len(data) > MAX_BYTES:
        raise DomainError(413, "too_large", "The file is larger than 3 MB. Paste the job description text instead.")
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        text = pdf_text(data)
    elif name.endswith(".docx") or data[:2] == b"PK":
        text = docx_text(data)
    elif name.endswith(".doc"):
        raise DomainError(422, "old_word", "Old Word (.doc) files are not supported. Save it as .docx or PDF, or paste the text.")
    else:
        text = data.decode("utf-8", "ignore")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    if len(text) < 40:
        raise DomainError(422, "no_text", "No readable text was found. A scanned PDF has no text layer: paste the text instead.")
    return text[:MAX_CHARS]


# ------------------------------------------------------------------ analysis

JD_SYSTEM = """You read a job description and plan a coding assessment for interview candidates on HexaIQ.

HexaIQ problems: the candidate writes solve(payload), taking one JSON object and returning one JSON object, by prompting
an AI; then bugs are planted in their solution and they fix them by hand. Problems are self-contained business
scenarios (no databases, files, networks or frameworks), solvable in 25-55 minutes.

From the job description, return ONLY a JSON object:
{"role": "<job title>", "seniority": "junior|mid|senior", "years": <minimum years of experience or null>,
 "skills": ["<up to 10 skills the job needs, most important first>"],
 "languages": ["<programming languages the job uses, from: {languages}>"],
 "domain": "<the business domain, e.g. payments, retail, healthcare>",
 "topics": ["<5 problem scenarios that test the real work of this job, each one short sentence, most relevant first>"],
 "recommended": {"problems": <1-5>, "difficulties": ["easy|medium|hard", ...], "minutes": <total minutes>},
 "summary": "<two sentences: what the job needs and what the assessment should test>"}
Recommend difficulties by seniority (junior: mostly easy and medium; mid: medium; senior: medium and hard) and about
30 minutes per easy, 40 per medium and 55 per hard problem. Use only what the text supports; do not invent requirements."""

SKILL_WORDS = ["python", "java", "javascript", "typescript", "c++", "c#", "golang", "sql", "rest api", "microservices", "data structures",
               "algorithms", "spring", "django", "flask", "react", "node", "aws", "azure", "docker", "kubernetes", "kafka", "spark",
               "pandas", "machine learning", "testing", "unit testing", "debugging", "git", "linux", "etl", "data engineering",
               "payments", "security", "performance", "concurrency", "object-oriented", "problem solving"]
LANG_WORDS = {"python": r"\bpython\b", "javascript": r"\b(javascript|typescript|node(\.js)?|react)\b", "java": r"\bjava\b(?!script)",
              "cpp": r"c\+\+", "c": r"\bc\b(?![+#])(?= programming| language|,|/)", "csharp": r"c#|\.net\b", "go": r"\bgolang\b|\bgo\b(?= developer| language|,)"}
DOMAINS = {"payments": ["payment", "fintech", "bank", "transaction", "upi", "card"], "retail": ["retail", "e-commerce", "ecommerce", "order", "inventory", "cart"],
           "healthcare": ["health", "patient", "clinical", "hospital"], "logistics": ["logistics", "shipment", "delivery", "fleet", "warehouse"],
           "insurance": ["insurance", "claim", "policy holder", "underwriting"], "telecom": ["telecom", "network operator", "billing"],
           "travel": ["travel", "booking", "airline", "hotel"], "hr": ["payroll", "attendance", "leave management", "hr "]}
TOPICS = {"payments": ["Settle a day's card and UPI transactions with refunds and duplicates", "Detect suspicious transactions by amount and frequency rules",
                       "Compute merchant fees with tiered rates", "Reconcile bank statement lines with ledger entries", "Split a bill across payers with rounding rules"],
          "retail": ["Reserve stock for orders without overselling", "Apply stacked discount rules to a cart", "Rank products by sales and returns",
                     "Plan restocking from sales velocity", "Validate and total customer orders"],
          "healthcare": ["Schedule patient appointments without double booking", "Flag abnormal lab results by reference ranges",
                         "Compute medication dose schedules", "Triage patients by priority rules", "Summarise ward bed occupancy"],
          "logistics": ["Assign shipments to trucks by weight limits", "Compute delivery ETAs with hub transfers", "Batch orders into pick routes",
                        "Track shipment status timelines", "Price parcels by zone and weight"],
          "insurance": ["Validate claims against policy limits", "Compute premiums with risk factors", "Detect duplicate claims",
                        "Age outstanding claims into buckets", "Rank renewals by churn risk rules"],
          "telecom": ["Rate call records into a bill", "Detect dropped-call patterns per tower", "Apply data-pack quotas to usage",
                      "Summarise roaming charges", "Rank plans for a usage profile"],
          "travel": ["Allocate hotel rooms to bookings", "Price fares with seasonal rules", "Detect overlapping itineraries",
                     "Rebook passengers after a cancellation", "Summarise loyalty points"],
          "hr": ["Compute payroll with overtime and deductions", "Summarise attendance and leave balances", "Rank candidates by weighted scores",
                 "Detect timesheet overlaps", "Plan shift rosters within hour limits"],
          "general": ["Rate-limit API requests per client", "Aggregate API usage logs by endpoint", "Route support tickets by priority and skills",
                      "Merge overlapping meeting bookings", "Reconcile an inventory ledger"]}


def recommend(seniority: str, n: int | None = None) -> dict:
    plan = {"junior": ["easy", "medium", "easy", "medium", "medium"], "mid": ["medium", "medium", "hard", "medium", "easy"],
            "senior": ["medium", "hard", "hard", "medium", "hard"]}[seniority if seniority in ("junior", "mid", "senior") else "mid"]
    n = n or (2 if seniority == "junior" else 3)
    d = plan[:n]
    return {"problems": n, "difficulties": d, "minutes": sum({"easy": 30, "medium": 40, "hard": 55}[x] for x in d)}


def keyword_analysis(text: str, languages: list[str]) -> dict:
    """Demo/test environments (no AI): a plain reading of the job description."""
    low = text.lower()
    first = next((ln.strip() for ln in text.splitlines() if 3 < len(ln.strip()) < 90), "the role")
    m = re.search(r"(\d+)\s*\+?\s*(?:-\s*\d+\s*)?(?:years|yrs)", low)
    years = int(m.group(1)) if m else None
    if re.search(r"\b(senior|lead|principal|staff|architect)\b", low) or (years or 0) >= 6:
        seniority = "senior"
    elif re.search(r"\b(junior|fresher|graduate|entry[- ]level|trainee|intern)\b", low) or (years is not None and years <= 1):
        seniority = "junior"
    else:
        seniority = "mid"
    skills = [w for w in SKILL_WORDS if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low)][:10]
    langs = [k for k, rx in LANG_WORDS.items() if k in languages and re.search(rx, low)] or ["python"]
    domain = max(DOMAINS, key=lambda d: sum(low.count(w) for w in DOMAINS[d]))
    if not any(low.count(w) for w in DOMAINS[domain]):
        domain = "general"
    rec = recommend(seniority)
    return {"role": first[:120], "seniority": seniority, "years": years, "skills": skills, "languages": langs, "domain": domain,
            "topics": TOPICS[domain], "recommended": rec,
            "summary": f"A {seniority}-level {first[:80]} role{(' using ' + ', '.join(skills[:4])) if skills else ''}. "
                       f"The assessment should test {domain if domain != 'general' else 'everyday business'} logic the job involves, then debugging."}


def clean_analysis(a: dict, languages: list[str]) -> dict:
    sen = str(a.get("seniority") or "mid").lower()
    sen = sen if sen in ("junior", "mid", "senior") else "mid"
    rec = a.get("recommended") if isinstance(a.get("recommended"), dict) else {}
    try:
        n = max(1, min(5, int(rec.get("problems") or 0))) or None
    except (TypeError, ValueError):
        n = None
    base = recommend(sen, n)
    diffs = [d for d in (rec.get("difficulties") or []) if d in ("easy", "medium", "hard")][:base["problems"]]
    diffs = diffs + base["difficulties"][len(diffs):]
    try:
        minutes = max(15, min(240, int(rec.get("minutes") or 0))) or None
    except (TypeError, ValueError):
        minutes = None
    s = lambda v, n: str(v or "")[:n]
    return {"role": s(a.get("role"), 120) or "the role", "seniority": sen,
            "years": a.get("years") if isinstance(a.get("years"), int) else None,
            "skills": [s(x, 60) for x in (a.get("skills") or []) if isinstance(x, str)][:10],
            "languages": [x for x in (a.get("languages") or []) if x in languages] or ["python"],
            "domain": s(a.get("domain"), 60) or "general",
            "topics": [s(x, 200) for x in (a.get("topics") or []) if isinstance(x, str)][:5] or TOPICS["general"],
            "recommended": {"problems": base["problems"], "difficulties": diffs, "minutes": minutes or sum({"easy": 30, "medium": 40, "hard": 55}[x] for x in diffs)},
            "summary": s(a.get("summary"), 600)}


class JdIn(BaseModel):
    text: str | None = Field(default=None, max_length=60000)
    filename: str | None = Field(default=None, max_length=200)
    data_b64: str | None = Field(default=None, max_length=4_200_000)


@router.post("/api/builder/jd")
def analyse_jd(body: JdIn, ctx: Ctx = Depends(role("ADMIN")), db=Depends(get_db)):
    from . import auth
    from .builder import LANG_NAMES, _json, _languages, _llm, _mode
    auth.rate_limit(db, f"builder-jd:{ctx.user.id}", 10, 600)
    if body.data_b64:
        try:
            data = base64.b64decode(body.data_b64, validate=True)
        except ValueError as e:
            raise DomainError(422, "bad_file", "The file could not be uploaded. Try again or paste the text.") from e
        text = read_document(body.filename or "upload", data)
    elif body.text and len(body.text.strip()) >= 40:
        text = body.text.strip()[:MAX_CHARS]
    else:
        raise DomainError(422, "no_text", "Upload a job description (PDF, Word or text) or paste at least a few lines of it.")
    langs = _languages()
    mode = _mode(ctx.user.org_id)
    if mode == "SCRIPTED":
        analysis = keyword_analysis(text, langs)
    else:
        system = JD_SYSTEM.replace("{languages}", ", ".join(f"{k} ({LANG_NAMES.get(k, k)})" for k in langs))
        out = _json(_llm(system, [{"role": "user", "content": "Job description:\n\n" + text}], 3000, ctx.user.org_id))
        if not out:
            raise DomainError(502, "ai_unreadable", "The AI's analysis could not be read. Press Analyse again.")
        analysis = clean_analysis(out, langs)
    return {"analysis": analysis, "chars": len(text), "mode": mode}
