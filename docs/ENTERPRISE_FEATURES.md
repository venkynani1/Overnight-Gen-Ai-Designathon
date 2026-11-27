# Enhancements added on 27–28 November 2026

| Area | What exists now | Where |
|---|---|---|
| Typing bug | Root cause fixed: dialogs re-focused themselves on every parent render. Regression test types continuously. | `apps/web/src/components/ui.tsx`, `tests/e2e` |
| Credits | Candidates and the cohort view see AI usage as a percentage of a 100% allocation with a hover breakdown. Token accounting is unchanged in the backend. | `token-meter.tsx`, workspace, preflight, result, cohort |
| Assessment lifecycle | Create, duplicate, archive/restore, delete (only when nobody has started), pass mark, difficulty, skill tags, deadline, link validity, add candidates later, CSV upload, search, candidate-view preview API | `/admin/assessments`, `forgeiq/extras.py` |
| Email invitations | Editable templates with placeholders and live preview; delivery through Gmail/SMTP or Resend; delivery log per candidate; resend issues a new single-use link and revokes the old one | `/admin/emails`, `forgeiq/mailer.py` |
| Proctoring (optional) | Per-assessment: tab-switch detection, full-screen enforcement, large-paste monitoring, warning limit, policy (flag or auto-submit), explicit candidate consent, events in the evaluator's integrity log | assessment form, preflight, workspace, `enforce_proctoring` |
| Workspace | Explorer with folders and files, file tabs, read-only test/config/README files, editor theme switch, reset to starter, renamed bottom panels | `/session/[id]` |
| Languages | Python and JavaScript (Node.js). The administrator enables languages per assessment; the candidate picks one before starting. Starter code, runtime, editor mode and assistant follow the choice. JavaScript packs for all four challenges are verified by `tests/test_languages.py`. | `forgeiq/languages.py`, `runner.py`, `services/runner` |
| Camera, microphone, identity | Optional per assessment, consent required. Camera/microphone must stay on (presence only: nothing is recorded or uploaded; switching off counts as a warning). Identity confirmation stores one photo and the typed name for evaluators only. | assessment form, preflight, workspace, review page |
| Dashboard | Totals, active assessments, invited/started, completion rate, average score, pass/fail | `/admin` |

## Email configuration
| Variable | Purpose |
|---|---|
| `SMTP_USER`, `SMTP_PASSWORD` | SMTP sign-in. For Gmail use an App Password (requires 2-Step Verification). `SMTP_HOST`/`SMTP_PORT` default to `smtp.gmail.com:587`. |
| `EMAIL_FROM` | Sender address (defaults to `SMTP_USER`). |
| `RESEND_API_KEY` + `EMAIL_FROM` | Alternative provider (Resend HTTP API). |
| `COMPANY_NAME` | Shown in the email header and `{{company_name}}` (default "Hexaware Technologies"). |

An invitation is recorded as `SENT` only when the mail server or provider accepted it; otherwise `NOT_CONFIGURED` or `FAILED` with the reason.

## Not implemented (from the enhancement brief)
- Languages beyond Python and JavaScript; switching language after starting (code history is per session, one language).
- In JavaScript the debug round always uses the disclosed prepared variant (the mutation engine is Python-only), and the scripted replay assistant only covers the payment task.
- Video/audio recording, face matching or automated identity verification. The identity photo is for a human evaluator to compare.
- Camera, microphone and identity capture were not exercised in an automated browser test (they need real devices); the server-side rules are tested.
- Multi-question assessments and per-question time limits; custom scoring weights (the 40/10/30/20 weights are fixed by the organiser).
- Plagiarism/similarity detection, memory-usage measurement, language-wise analytics.
- Environment settings such as packages, compiler flags and per-challenge CPU/memory limits are fixed platform values, shown read-only.
- Application-wide dark theme (the editor has a theme switch), logo image in emails (text wordmark only), admin UI for the candidate-view preview.
- Email delivery was tested with provider-shaped fakes only until real credentials are configured.
