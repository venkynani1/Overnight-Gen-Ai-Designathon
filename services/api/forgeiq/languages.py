"""Platform language packs. Tests are language-neutral (JSON in, JSON out), so a pack needs a starter and a reference.
The DEBUG round mutates the candidate's own code with the same comparison recipes in both languages (AST for Python,
token-exact for JavaScript). VARIANT is kept only for historic sessions. Packs are verified by tests/test_languages.py."""
STARTERS = {"javascript": "function solve(payload) {\n  // Implement the contract from the challenge statement.\n  throw new Error(\"not implemented\");\n}\n"}
REFERENCE = {}
VARIANT = {}
REFERENCE[("javascript", 'payment-settlement')] = 'function solve(payload) {\n  const seen = new Map();\n  for (const event of payload.events) {\n    if (event.status !== "SETTLED") continue;\n    if (event.settled_at_s > payload.cutoff_s) continue;\n    seen.set(event.transaction_id, event.amount_paise);\n  }\n  const ids = [...seen.keys()].sort();\n  let net = 0;\n  for (const v of seen.values()) net += v;\n  return { net_paise: net, count: ids.length, transaction_ids: ids };\n}\n'
VARIANT[("javascript", 'payment-settlement')] = 'function solve(payload) {\n  const seen = new Map();\n  for (const event of payload.events) {\n    if (event.status !== "SETTLED") continue;\n    if (event.settled_at_s >= payload.cutoff_s) continue;\n    seen.set(event.transaction_id, event.amount_paise);\n  }\n  const ids = [...seen.keys()].sort();\n  let net = 0;\n  for (const v of seen.values()) net += v;\n  return { net_paise: net, count: ids.length, transaction_ids: ids };\n}\n'
REFERENCE[("javascript", 'inventory-reservation')] = 'function solve(payload) {\n  const stock = { ...payload.stock };\n  const need = {};\n  for (const line of payload.order) need[line.sku] = (need[line.sku] || 0) + line.qty;\n  for (const [sku, qty] of Object.entries(need)) {\n    if ((stock[sku] || 0) < qty) return { accepted: false, remaining_stock: { ...payload.stock } };\n  }\n  for (const [sku, qty] of Object.entries(need)) stock[sku] -= qty;\n  return { accepted: true, remaining_stock: stock };\n}\n'
VARIANT[("javascript", 'inventory-reservation')] = 'function solve(payload) {\n  const stock = { ...payload.stock };\n  const need = {};\n  for (const line of payload.order) need[line.sku] = (need[line.sku] || 0) + line.qty;\n  for (const [sku, qty] of Object.entries(need)) {\n    if ((stock[sku] || 0) <= qty) return { accepted: false, remaining_stock: { ...payload.stock } };\n  }\n  for (const [sku, qty] of Object.entries(need)) stock[sku] -= qty;\n  return { accepted: true, remaining_stock: stock };\n}\n'
REFERENCE[("javascript", 'rate-limiter')] = 'function solve(payload) {\n  const windowStart = payload.now_s - payload.window_s;\n  let count = 0;\n  for (const t of payload.timestamps) {\n    if (t > windowStart && t <= payload.now_s) count += 1;\n  }\n  return { count, allowed: count < payload.limit, remaining: Math.max(0, payload.limit - count) };\n}\n'
VARIANT[("javascript", 'rate-limiter')] = 'function solve(payload) {\n  const windowStart = payload.now_s - payload.window_s;\n  let count = 0;\n  for (const t of payload.timestamps) {\n    if (t >= windowStart && t <= payload.now_s) count += 1;\n  }\n  return { count, allowed: count < payload.limit, remaining: Math.max(0, payload.limit - count) };\n}\n'


REFERENCE[("javascript", "inventory-ledger")] = """function solve(payload) {
  const as_of = payload.as_of_seq;
  const balances = { ...payload.opening };
  const seen = new Set();
  let applied = 0;
  for (const move of payload.movements) {
    if (move.seq > as_of) continue;
    if (seen.has(move.id)) continue;
    seen.add(move.id);
    let qty = move.qty;
    if (move.type === "OUT") qty = -qty;
    balances[move.sku] = (balances[move.sku] || 0) + qty;
    applied += 1;
  }
  const negative = Object.keys(balances).filter((sku) => balances[sku] < 0).sort();
  return { balances, negative_skus: negative, movements_applied: applied };
}
"""
REFERENCE[("javascript", "api-usage-log")] = """function solve(payload) {
  const start = payload.window_start_s;
  const end = payload.window_end_s;
  const stats = new Map();
  let slowest = null;
  let total = 0;
  for (const record of payload.records) {
    const ts = record.ts_s;
    if (ts < start) continue;
    if (ts >= end) continue;
    total += 1;
    if (!stats.has(record.api_key)) stats.set(record.api_key, [0, 0]);
    const entry = stats.get(record.api_key);
    entry[0] += 1;
    if (record.status >= 500) entry[1] += 1;
    if (slowest === null || record.latency_ms > slowest) slowest = record.latency_ms;
  }
  const rows = [...stats].map(([key, v]) => ({ api_key: key, requests: v[0], errors: v[1] }));
  rows.sort((a, b) => b.requests - a.requests || (a.api_key < b.api_key ? -1 : a.api_key > b.api_key ? 1 : 0));
  return { total_requests: total, by_key: rows, slowest_ms: slowest };
}
"""
REFERENCE[("javascript", "ticket-priority")] = """const TIER = { gold: 0, silver: 1, standard: 2 };

function solve(payload) {
  const now = payload.now_s;
  const breached = new Set();
  for (const ticket of payload.tickets) {
    const age = now - ticket.created_s;
    if (age >= ticket.sla_s) breached.add(ticket.id);
  }
  const key = (t) => [breached.has(t.id) ? 0 : 1, t.severity, TIER[t.customer_tier], t.created_s, t.id];
  const cmp = (a, b) => {
    const x = key(a), y = key(b);
    for (let i = 0; i < x.length; i++) {
      if (x[i] < y[i]) return -1;
      if (x[i] > y[i]) return 1;
    }
    return 0;
  };
  const order = [...payload.tickets].sort(cmp).map((t) => t.id);
  const late = [...breached].sort();
  return { order, breached: late, breached_count: late.length };
}
"""


def supported(slug: str) -> list[str]:
    """Languages a candidate may choose for this problem: Python always; JavaScript when a validated JavaScript
    pack exists. The DEBUG bug is a deterministic comparison mutation of the candidate's own code in either language."""
    from .config import get_settings
    if not get_settings().enable_javascript:
        return ["python"]
    return ["python"] + (["javascript"] if ("javascript", slug) in REFERENCE else [])
