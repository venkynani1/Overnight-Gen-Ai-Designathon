// Client API bindings. The CSRF token is kept in memory only and re-read from /api/auth/me after a reload.
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public extra: Record<string, any> = {}) { super(message); }
}

let csrf = "";
export const setCsrf = (t: string) => { csrf = t; };

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const method = opts.method || (opts.body !== undefined ? "POST" : "GET");
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method, credentials: "same-origin",
      headers: { ...(opts.body !== undefined ? { "Content-Type": "application/json" } : {}), ...(method !== "GET" ? { "X-CSRF-Token": csrf } : {}) },
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "offline", "Cannot reach the server. Check your connection; your work is kept in this tab.");
  }
  if (!res.ok) {
    let e: any = {};
    try { e = (await res.json()).error || {}; } catch { /* non-JSON error */ }
    const { code = "error", message = `Request failed (${res.status}).`, ...extra } = e;
    throw new ApiError(res.status, code, message, extra);
  }
  return res.json();
}

export type Me = { user: { id: string; email: string; display_name: string; role: "ADMIN" | "CANDIDATE" | "EVALUATOR" | "SUPER_ADMIN"; must_change_password?: boolean };
  org?: { id: string; name: string; status: string; is_platform: boolean } | null; csrf_token: string; demo_mode: boolean };

export async function loadMe(): Promise<Me> {
  const me = await api<Me>("/auth/me");
  setCsrf(me.csrf_token);
  return me;
}

export const homeFor = (role: string) => (role === "SUPER_ADMIN" ? "/super" : role === "ADMIN" ? "/admin" : role === "EVALUATOR" ? "/admin/results" : "/candidate");
export const inr = (n: number | null | undefined) => (n === null || n === undefined ? "—" : "₹" + Number(n).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
export const fmt = (n: number | null | undefined) => (n === null || n === undefined ? "—" : n.toLocaleString("en-US"));
export const score = (n: number | null | undefined) => (n === null || n === undefined ? "—" : (Math.round(n * 10) / 10).toString());
export const clock = (s: number) => { const t = Math.max(0, Math.floor(s)); return `${String(Math.floor(t / 60)).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`; };
export const when = (iso?: string | null) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "—");
