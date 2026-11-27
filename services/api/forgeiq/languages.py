"""Platform language packs. Tests are language-neutral (JSON in, JSON out), so a pack only needs a starter and, for the
debug round, a prepared debug variant. The AST mutation engine is Python-only; other languages use the disclosed
prepared variant, which is validated by real runs before the debug round opens. Packs are verified by tests/test_languages.py."""
STARTERS = {"javascript": "function solve(payload) {\n  // Implement the contract from the challenge statement.\n  throw new Error(\"not implemented\");\n}\n"}
REFERENCE = {}
VARIANT = {}
REFERENCE[("javascript", 'payment-settlement')] = 'function solve(payload) {\n  const seen = new Map();\n  for (const event of payload.events) {\n    if (event.status !== "SETTLED") continue;\n    if (event.settled_at_s > payload.cutoff_s) continue;\n    seen.set(event.transaction_id, event.amount_paise);\n  }\n  const ids = [...seen.keys()].sort();\n  let net = 0;\n  for (const v of seen.values()) net += v;\n  return { net_paise: net, count: ids.length, transaction_ids: ids };\n}\n'
VARIANT[("javascript", 'payment-settlement')] = 'function solve(payload) {\n  const seen = new Map();\n  for (const event of payload.events) {\n    if (event.status !== "SETTLED") continue;\n    if (event.settled_at_s >= payload.cutoff_s) continue;\n    seen.set(event.transaction_id, event.amount_paise);\n  }\n  const ids = [...seen.keys()].sort();\n  let net = 0;\n  for (const v of seen.values()) net += v;\n  return { net_paise: net, count: ids.length, transaction_ids: ids };\n}\n'
REFERENCE[("javascript", 'inventory-reservation')] = 'function solve(payload) {\n  const stock = { ...payload.stock };\n  const need = {};\n  for (const line of payload.order) need[line.sku] = (need[line.sku] || 0) + line.qty;\n  for (const [sku, qty] of Object.entries(need)) {\n    if ((stock[sku] || 0) < qty) return { accepted: false, remaining_stock: { ...payload.stock } };\n  }\n  for (const [sku, qty] of Object.entries(need)) stock[sku] -= qty;\n  return { accepted: true, remaining_stock: stock };\n}\n'
VARIANT[("javascript", 'inventory-reservation')] = 'function solve(payload) {\n  const stock = { ...payload.stock };\n  const need = {};\n  for (const line of payload.order) need[line.sku] = (need[line.sku] || 0) + line.qty;\n  for (const [sku, qty] of Object.entries(need)) {\n    if ((stock[sku] || 0) <= qty) return { accepted: false, remaining_stock: { ...payload.stock } };\n  }\n  for (const [sku, qty] of Object.entries(need)) stock[sku] -= qty;\n  return { accepted: true, remaining_stock: stock };\n}\n'
REFERENCE[("javascript", 'rate-limiter')] = 'function solve(payload) {\n  const windowStart = payload.now_s - payload.window_s;\n  let count = 0;\n  for (const t of payload.timestamps) {\n    if (t > windowStart && t <= payload.now_s) count += 1;\n  }\n  return { count, allowed: count < payload.limit, remaining: Math.max(0, payload.limit - count) };\n}\n'
VARIANT[("javascript", 'rate-limiter')] = 'function solve(payload) {\n  const windowStart = payload.now_s - payload.window_s;\n  let count = 0;\n  for (const t of payload.timestamps) {\n    if (t >= windowStart && t <= payload.now_s) count += 1;\n  }\n  return { count, allowed: count < payload.limit, remaining: Math.max(0, payload.limit - count) };\n}\n'
REFERENCE[("javascript", 'ticket-routing')] = 'const RANK = { P1: 0, P2: 1, P3: 2, P4: 3 };\n\nfunction solve(payload) {\n  const tickets = [...payload.tickets].sort((a, b) =>\n    RANK[a.severity] - RANK[b.severity] || a.deadline_s - b.deadline_s || a.created_s - b.created_s || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));\n  return { order: tickets.map((t) => t.id) };\n}\n'
VARIANT[("javascript", 'ticket-routing')] = 'const RANK = { P1: 0, P2: 1, P3: 2, P4: 3 };\n\nfunction solve(payload) {\n  const tickets = [...payload.tickets].sort((a, b) =>\n    RANK[a.severity] - RANK[b.severity] || a.deadline_s - b.deadline_s || b.created_s - a.created_s || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));\n  return { order: tickets.map((t) => t.id) };\n}\n'


def supported(slug: str) -> list[str]:
    """Python is the MVP language. JavaScript stays implemented but is offered only when ENABLE_JAVASCRIPT=true,
    because its debug round still relies on a prepared variant rather than a deterministic mutation."""
    from .config import get_settings
    if not get_settings().enable_javascript:
        return ["python"]
    return ["python"] + sorted({lang for (lang, s) in VARIANT if s == slug})
