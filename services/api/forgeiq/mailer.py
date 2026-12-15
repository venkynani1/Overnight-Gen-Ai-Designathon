"""Invitation email: templates with placeholders, branded HTML, delivery through the Resend HTTP API.
A message is recorded as SENT only when the provider accepts it. Without credentials nothing is sent and the
invitation is logged as NOT_CONFIGURED."""
from __future__ import annotations

import html
import re

import httpx

from . import models as m
from .config import get_settings

PLACEHOLDERS = ["candidate_name", "assessment_name", "assessment_duration", "assessment_link", "assessment_deadline", "company_name", "support_contact"]
DEFAULT_SUBJECT = "{{company_name}} — your technical assessment: {{assessment_name}}"
DEFAULT_BODY = """Dear {{candidate_name}},

You have been invited to take the {{assessment_name}} technical assessment for {{company_name}}.

What to expect
- Duration: {{assessment_duration}}. The timer starts when you press Start and cannot be paused.
- Complete it by: {{assessment_deadline}}.
- You will work with an integrated AI assistant, run tests, and repair a defect. Read the instructions page before you begin.
- Use a laptop or desktop with a current browser and a stable connection.

Your personal assessment link (single use, do not share):
{{assessment_link}}

If you have any difficulty accessing the assessment, contact {{support_contact}}.

Good luck,
{{company_name}} Talent Team"""
DEFAULT_FOOTER = ("This message and its link are confidential and intended only for the named candidate. If you received it in error, "
                  "please delete it. Please do not reply with personal or sensitive information.")


def ensure_default(db, org_id: str) -> m.EmailTemplate:
    from sqlalchemy import select
    t = db.execute(select(m.EmailTemplate).where(m.EmailTemplate.org_id == org_id, m.EmailTemplate.is_default)).scalars().first()
    if t is None:
        t = m.EmailTemplate(org_id=org_id, name="Assessment invitation (default)", subject=DEFAULT_SUBJECT, body=DEFAULT_BODY,
                            support_contact="your recruitment contact", footer=DEFAULT_FOOTER, is_default=True)
        db.add(t)
        db.flush()
    return t


def email_hash(email: str) -> str:
    import hashlib
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def optout_token(email: str) -> str:
    import hashlib
    import hmac as _h
    return _h.new((get_settings().app_secret or "hexaiq").encode(), email.strip().lower().encode(), hashlib.sha256).hexdigest()[:32]


def optout_link(email: str) -> str:
    import base64
    e = base64.urlsafe_b64encode(email.strip().lower().encode()).decode().rstrip("=")
    return f"{get_settings().public_url}/email/opt-out?e={e}&t={optout_token(email)}"


def opted_out(db, email: str) -> bool:
    return db.get(m.EmailOptOut, email_hash(email)) is not None


def fill(text: str, values: dict) -> str:
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda mm: str(values.get(mm.group(1), mm.group(0))), text)


def render(template: m.EmailTemplate | dict, values: dict) -> dict:
    g = (lambda k: template[k]) if isinstance(template, dict) else (lambda k: getattr(template, k))
    values = {"company_name": get_settings().company_name, "support_contact": g("support_contact") or "your recruitment contact", **values}
    subject, body, footer = fill(g("subject"), values), fill(g("body"), values), fill(g("footer") or "", values)
    link = values.get("assessment_link", "")
    paras = []
    for block in html.escape(body).split("\n\n"):
        if link and html.escape(link) in block:
            block = block.replace(html.escape(link), f'<a href="{html.escape(link)}" style="display:inline-block;background:#0b3a8f;color:#ffffff;'
                                  f'padding:12px 22px;border-radius:6px;text-decoration:none;font-weight:600">Open your assessment</a>'
                                  f'<br><span style="font-size:12px;color:#64748b;word-break:break-all">{html.escape(link)}</span>')
        paras.append('<p style="margin:0 0 16px;line-height:1.6">' + block.replace("\n", "<br>") + "</p>")
    company = html.escape(values["company_name"])
    page = (f'<div style="background:#f1f5f9;padding:24px;font-family:Segoe UI,Arial,sans-serif;color:#0f172a">'
            f'<div style="max-width:620px;margin:0 auto;background:#ffffff;border-radius:8px;overflow:hidden;border:1px solid #e2e8f0">'
            f'<div style="background:#0b1f4d;padding:20px 28px;color:#ffffff;font-size:20px;font-weight:700;letter-spacing:.3px">{company}'
            f'<div style="font-size:12px;font-weight:400;opacity:.8;margin-top:2px">Technical Assessment</div></div>'
            f'<div style="padding:28px;font-size:14px">{"".join(paras)}</div>'
            f'<div style="padding:16px 28px;background:#f8fafc;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b;line-height:1.5">{html.escape(footer)}'
            + (f'<br><br>You received this because {company} invited you to an assessment on HexaIQ. '
               f'<a href="{html.escape(values["unsubscribe_link"])}" style="color:#475569">Unsubscribe from assessment invitations</a>.' if values.get("unsubscribe_link") else "")
            + '</div></div></div>')
    unresolved = sorted(set(re.findall(r"\{\{\s*(\w+)\s*\}\}", subject + body + footer)))
    text = body + ("\n\n" + footer if footer else "")
    if values.get("unsubscribe_link"):
        text += f"\n\nYou received this because {values['company_name']} invited you to an assessment on HexaIQ. Unsubscribe: {values['unsubscribe_link']}"
    return {"subject": subject, "text": text, "html": page, "unresolved_placeholders": unresolved, "unsubscribe": values.get("unsubscribe_link")}


FREE_MAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "yahoo.co.in", "icloud.com", "rediffmail.com"}


def _free_mail(addr: str) -> bool:
    """Resend refuses to send from public mailbox domains, so such a sender falls through to SMTP."""
    return addr.rsplit("@", 1)[-1].strip(" >").lower() in FREE_MAIL


def provider_status() -> dict:
    s = get_settings()
    if s.resend_api_key and s.email_from and not _free_mail(s.email_from):   # Resend needs a verified domain of your own
        return {"ready": True, "provider": "resend", "from": s.email_from}
    if s.smtp_user and s.smtp_password:
        return {"ready": True, "provider": "smtp", "from": s.email_from or s.smtp_user, "host": s.smtp_host}
    missing = [k for k, v in (("SMTP_USER", s.smtp_user), ("SMTP_PASSWORD", s.smtp_password)) if not v]
    return {"ready": False, "provider": None, "missing": missing,
            "reason": f"No email provider is configured: {' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} not set on the API service "
                      "(or use RESEND_API_KEY + EMAIL_FROM). Invitations are logged but not sent."}


def _send_smtp(inv: m.Invitation, rendered: dict, s) -> None:
    import smtplib
    from email.message import EmailMessage
    from email.utils import formataddr, make_msgid
    msg = EmailMessage()
    sender = s.email_from or s.smtp_user
    msg["From"], msg["To"], msg["Subject"] = formataddr((s.company_name + " Assessments", sender)), inv.email, rendered["subject"]
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    if rendered.get("unsubscribe"):
        msg["List-Unsubscribe"] = f"<{rendered['unsubscribe']}>"
    msg.set_content(rendered["text"])
    msg.add_alternative(rendered["html"], subtype="html")
    stage = "connect"
    try:
        # port 465 is TLS from the first byte (Office 365 / Gmail both also offer 587 with STARTTLS)
        smtp = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20) if s.smtp_port == 465 else smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20)
        with smtp:
            smtp.ehlo()
            if s.smtp_port != 465:
                stage = "encrypt"
                smtp.starttls()
                smtp.ehlo()
            stage = "sign-in"
            smtp.login(s.smtp_user, s.smtp_password.replace(" ", ""))
            stage = "send"
            refused = smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        inv.status, inv.error = "FAILED", f"The mail server rejected the sign-in ({e.smtp_code}). Check SMTP_USER and the app password."
        return
    except (smtplib.SMTPException, OSError) as e:
        detail = str(e)[:160] or type(e).__name__
        hint = (" The server closed the connection: Gmail does this when it blocks or rate-limits an account sending from cloud "
                "servers. Use the company's mail relay (for example smtp.office365.com) or a transactional provider." if isinstance(e, smtplib.SMTPServerDisconnected) else "")
        inv.status, inv.error = "FAILED", f"{type(e).__name__} during {stage}: {detail}.{hint}"
        return
    if refused:
        inv.status, inv.error = "FAILED", f"Recipient refused by the mail server: {list(refused)[:1]}"
    else:  # accepted by the SMTP server for delivery
        inv.status, inv.provider_message_id, inv.error, inv.sent_at = "SENT", msg["Message-ID"], None, m.now()


def send(inv: m.Invitation, rendered: dict):
    """Mutates the invitation log row with the true outcome."""
    s = get_settings()
    inv.attempts = (inv.attempts or 0) + 1
    status = provider_status()
    if not status["ready"]:
        inv.status, inv.error, inv.provider = "NOT_CONFIGURED", "Email provider is not configured; nothing was sent.", None
        return
    inv.provider = status["provider"]
    if status["provider"] == "smtp":
        return _send_smtp(inv, rendered, s)
    try:
        r = httpx.post("https://api.resend.com/emails", timeout=20, headers={"Authorization": f"Bearer {s.resend_api_key}"},
                       json={"from": s.email_from, "to": [inv.email], "subject": rendered["subject"], "html": rendered["html"], "text": rendered["text"],
                             **({"headers": {"List-Unsubscribe": f"<{rendered['unsubscribe']}>"}} if rendered.get("unsubscribe") else {})})
    except httpx.HTTPError as e:
        inv.status, inv.error = "FAILED", f"{type(e).__name__}: could not reach the email provider"
        return
    if r.status_code in (200, 201, 202) and r.json().get("id"):
        inv.status, inv.provider_message_id, inv.error, inv.sent_at = "SENT", r.json()["id"], None, m.now()
    else:
        inv.status, inv.error = "FAILED", f"Provider rejected the message (HTTP {r.status_code}): {r.text[:200]}"
