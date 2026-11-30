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
    out = ["python"] + (["javascript"] if ("javascript", slug) in REFERENCE else [])
    if get_settings().toolchain_snapshot_id:   # compiled languages need the runner image with their compilers
        out += COMPILED
    return out


# ---- Compiled languages ------------------------------------------------------------------------------------------
# Same contract as Python/JavaScript: the candidate writes solve(payload) over JSON; the platform supplies the entry
# point. Each language uses one JSON library that is preinstalled in the runner image.
COMPILED = ["java", "cpp", "c", "csharp", "go"]
LABELS = {"python": "Python", "javascript": "JavaScript (Node.js)", "java": "Java 21", "cpp": "C++17", "c": "C (C17)",
          "csharp": "C# (.NET 8)", "go": "Go"}
CONTRACT = {
    "python": "Write `def solve(payload)` taking a dict and returning a JSON-serialisable dict.",
    "javascript": "Write `function solve(payload)` taking a parsed object and returning a JSON-serialisable value.",
    "java": "Write `class Solution { static Object solve(JSONObject payload) }` using org.json (import org.json.*;). Return a JSONObject (or JSONArray). Do not write a main method or a public class Main; the platform adds the entry point.",
    "cpp": "Write `nlohmann::json solve(const nlohmann::json& payload)` using nlohmann/json (#include <nlohmann/json.hpp>). Do not write main(); the platform adds it.",
    "c": "Write `cJSON *solve(const cJSON *payload)` using cJSON (#include \"cJSON.h\"). Return a new cJSON object. Do not write main(); the platform adds it.",
    "csharp": "Write `public static class Solution { public static JsonNode Solve(JsonNode payload) }` using System.Text.Json.Nodes. Do not write Main; the platform adds the entry point.",
    "go": "Write `func solve(payload map[string]any) any` in package main using encoding/json conventions (JSON numbers arrive as float64). Do not write func main(); the platform adds it.",
}
STARTERS.update({
    "java": "import org.json.*;\nimport java.util.*;\n\nclass Solution {\n    // Implement the contract from the problem statement.\n    static Object solve(JSONObject payload) {\n        throw new UnsupportedOperationException(\"not implemented\");\n    }\n}\n",
    "cpp": "#include <nlohmann/json.hpp>\n#include <string>\n#include <vector>\nusing json = nlohmann::json;\n\n// Implement the contract from the problem statement.\njson solve(const json& payload) {\n    throw std::runtime_error(\"not implemented\");\n}\n",
    "c": "#include \"cJSON.h\"\n#include <stdlib.h>\n#include <string.h>\n\n/* Implement the contract from the problem statement. Return a new cJSON object. */\ncJSON *solve(const cJSON *payload) {\n    return NULL; /* not implemented */\n}\n",
    "csharp": "using System;\nusing System.Linq;\nusing System.Collections.Generic;\nusing System.Text.Json.Nodes;\n\npublic static class Solution\n{\n    // Implement the contract from the problem statement.\n    public static JsonNode Solve(JsonNode payload)\n    {\n        throw new NotImplementedException();\n    }\n}\n",
    "go": "package main\n\n// Implement the contract from the problem statement.\n// JSON numbers arrive as float64; objects as map[string]any; arrays as []any.\nfunc solve(payload map[string]any) any {\n\tpanic(\"not implemented\")\n}\n",
})


def statement_for(statement: str, language: str) -> str:
    """The pinned statement says 'Implement solve(payload) in Python'; show each candidate their own language's contract."""
    import re
    if language == "python":
        return statement
    return re.sub(r"Implement `solve\(payload\)`(?: in Python)?\.", f"Implement `solve(payload)` in {LABELS.get(language, language)}. {CONTRACT.get(language, '')}",
                  statement, count=1)


# Reference packs for Payment Settlement in the compiled languages (used by the runner self-test).
REFERENCE[('java', 'payment-settlement')] = 'import org.json.*;\nimport java.util.*;\n\nclass Solution {\n    static Object solve(JSONObject payload) {\n        long cutoff = payload.getLong("cutoff_s");\n        Map<String, Long> seen = new TreeMap<>();\n        JSONArray events = payload.getJSONArray("events");\n        for (int i = 0; i < events.length(); i++) {\n            JSONObject e = events.getJSONObject(i);\n            if (!"SETTLED".equals(e.getString("status"))) continue;\n            if (e.getLong("settled_at_s") > cutoff) continue;\n            seen.put(e.getString("transaction_id"), e.getLong("amount_paise"));\n        }\n        long net = 0;\n        for (long v : seen.values()) net += v;\n        JSONObject out = new JSONObject();\n        out.put("net_paise", net);\n        out.put("count", seen.size());\n        out.put("transaction_ids", new JSONArray(seen.keySet()));\n        return out;\n    }\n}\n'
REFERENCE[('cpp', 'payment-settlement')] = '#include <nlohmann/json.hpp>\n#include <map>\n#include <string>\nusing json = nlohmann::json;\n\njson solve(const json& payload) {\n    long long cutoff = payload["cutoff_s"].get<long long>();\n    std::map<std::string, long long> seen;\n    for (const auto& e : payload["events"]) {\n        if (e["status"] != "SETTLED") continue;\n        if (e["settled_at_s"].get<long long>() > cutoff) continue;\n        seen[e["transaction_id"].get<std::string>()] = e["amount_paise"].get<long long>();\n    }\n    long long net = 0;\n    json ids = json::array();\n    for (const auto& kv : seen) { net += kv.second; ids.push_back(kv.first); }\n    return {{"net_paise", net}, {"count", seen.size()}, {"transaction_ids", ids}};\n}\n'
REFERENCE[('c', 'payment-settlement')] = '#include "cJSON.h"\n#include <stdlib.h>\n#include <string.h>\n\nstatic int by_id(const void *a, const void *b) { return strcmp(*(char *const *)a, *(char *const *)b); }\n\ncJSON *solve(const cJSON *payload) {\n    double cutoff = cJSON_GetObjectItem(payload, "cutoff_s")->valuedouble;\n    const cJSON *events = cJSON_GetObjectItem(payload, "events");\n    int n = cJSON_GetArraySize(events), k = 0;\n    char **ids = malloc(sizeof(char *) * (n + 1));\n    double *amount = malloc(sizeof(double) * (n + 1));\n    const cJSON *e;\n    cJSON_ArrayForEach(e, events) {\n        if (strcmp(cJSON_GetObjectItem(e, "status")->valuestring, "SETTLED") != 0) continue;\n        if (cJSON_GetObjectItem(e, "settled_at_s")->valuedouble > cutoff) continue;\n        const char *id = cJSON_GetObjectItem(e, "transaction_id")->valuestring;\n        int j;\n        for (j = 0; j < k; j++) if (strcmp(ids[j], id) == 0) break;\n        if (j == k) { ids[k] = (char *)id; k++; }\n        amount[j] = cJSON_GetObjectItem(e, "amount_paise")->valuedouble;\n    }\n    double net = 0;\n    for (int j = 0; j < k; j++) net += amount[j];\n    qsort(ids, k, sizeof(char *), by_id);\n    cJSON *out = cJSON_CreateObject();\n    cJSON_AddNumberToObject(out, "net_paise", net);\n    cJSON_AddNumberToObject(out, "count", k);\n    cJSON *arr = cJSON_AddArrayToObject(out, "transaction_ids");\n    for (int j = 0; j < k; j++) cJSON_AddItemToArray(arr, cJSON_CreateString(ids[j]));\n    return out;\n}\n'
REFERENCE[('csharp', 'payment-settlement')] = 'using System;\nusing System.Linq;\nusing System.Collections.Generic;\nusing System.Text.Json.Nodes;\n\npublic static class Solution\n{\n    public static JsonNode Solve(JsonNode payload)\n    {\n        long cutoff = payload["cutoff_s"].GetValue<long>();\n        var seen = new SortedDictionary<string, long>(StringComparer.Ordinal);\n        foreach (var e in payload["events"].AsArray())\n        {\n            if ((string)e["status"] != "SETTLED") continue;\n            if (e["settled_at_s"].GetValue<long>() > cutoff) continue;\n            seen[(string)e["transaction_id"]] = e["amount_paise"].GetValue<long>();\n        }\n        var ids = new JsonArray();\n        foreach (var k in seen.Keys) ids.Add(k);\n        return new JsonObject { ["net_paise"] = seen.Values.Sum(), ["count"] = seen.Count, ["transaction_ids"] = ids };\n    }\n}\n'
REFERENCE[('go', 'payment-settlement')] = 'package main\n\nimport "sort"\n\nfunc solve(payload map[string]any) any {\n\tcutoff := payload["cutoff_s"].(float64)\n\tseen := map[string]float64{}\n\tfor _, x := range payload["events"].([]any) {\n\t\te := x.(map[string]any)\n\t\tif e["status"] != "SETTLED" {\n\t\t\tcontinue\n\t\t}\n\t\tif e["settled_at_s"].(float64) > cutoff {\n\t\t\tcontinue\n\t\t}\n\t\tseen[e["transaction_id"].(string)] = e["amount_paise"].(float64)\n\t}\n\tids := make([]string, 0, len(seen))\n\tnet := 0.0\n\tfor k, v := range seen {\n\t\tids = append(ids, k)\n\t\tnet += v\n\t}\n\tsort.Strings(ids)\n\treturn map[string]any{"net_paise": int64(net), "count": len(ids), "transaction_ids": ids}\n}\n'
