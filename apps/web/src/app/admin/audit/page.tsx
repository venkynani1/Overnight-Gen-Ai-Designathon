"use client";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Button, Card, Spinner, inputCls } from "@/components/ui";

type Row = { id: string; at: string; actor: string | null; action: string; about: string; ok: boolean };

const day = (iso: string) => {
  const d = new Date(iso); const today = new Date(); const y = new Date(); y.setDate(today.getDate() - 1);
  if (d.toDateString() === today.toDateString()) return "Today";
  if (d.toDateString() === y.toDateString()) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: d.getFullYear() === today.getFullYear() ? undefined : "numeric" });
};
const time = (iso: string) => new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

export default function Audit() {
  const [text, setText] = useState(""); const [q, setQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setQ(text.trim()), 300); return () => clearTimeout(t); }, [text]);
  const qs = q ? `?q=${encodeURIComponent(q)}` : "";
  const rows = useQuery({ queryKey: ["audit", q], queryFn: () => api<Row[]>(`/admin/audit${qs}`) });
  const csv = async () => { const r = await fetch(`/api/admin/audit.csv${qs}`, { credentials: "include" }); const u = URL.createObjectURL(await r.blob()); const a = document.createElement("a"); a.href = u; a.download = "hexaiq-activity.csv"; a.click(); URL.revokeObjectURL(u); };
  const groups: [string, Row[]][] = [];
  for (const r of rows.data || []) { const d = day(r.at); const g = groups[groups.length - 1]; if (g && g[0] === d) g[1].push(r); else groups.push([d, [r]]); }

  return (
    <Shell roles={["ADMIN", "SUPER_ADMIN"]} title="Audit log" actions={<Button onClick={csv}><Download className="h-4 w-4" aria-hidden />Download</Button>}>
      <p className="mb-4 max-w-2xl text-sm text-slate-400">Who did what, and when. Every sign-in and change by your team is listed here automatically. Passwords and candidate answers are never recorded.</p>
      <input aria-label="Search the audit log" className={inputCls + " mb-4 max-w-sm"} placeholder="Search by person or action" value={text} onChange={(e) => setText(e.target.value)} />
      {rows.isLoading ? <Spinner /> : groups.length === 0 ? <Card className="p-6 text-sm text-slate-400">{q ? "Nothing matches that search." : "Nothing recorded yet."}</Card> : (
        <div className="max-w-3xl space-y-5">{groups.map(([d, list]) => (
          <section key={d}>
            <h2 className="mb-1.5 text-sm font-semibold text-slate-300">{d}</h2>
            <Card className="divide-y divide-slate-900">{list.map((r) => (
              <div key={r.id} className="flex gap-3 px-4 py-2.5 text-sm">
                <span className="w-16 shrink-0 tabular-nums text-slate-500">{time(r.at)}</span>
                <span className="min-w-0"><span className="font-medium text-slate-100">{r.actor || "Someone"}</span>{" "}
                  <span className="text-slate-300">{r.action.charAt(0).toLowerCase() + r.action.slice(1)}</span>
                  {r.about && <span className="text-slate-300">: <span className="text-slate-100">{r.about}</span></span>}
                  {!r.ok && !/^failed/i.test(r.action) && <span className="ml-1.5 text-xs font-medium text-red-300">(refused)</span>}</span>
              </div>))}</Card>
          </section>))}</div>)}
    </Shell>
  );
}
