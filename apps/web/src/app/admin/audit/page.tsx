"use client";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { api, when } from "@/lib/api";
import { Shell } from "@/components/shell";
import { Badge, Button, Card, Spinner, inputCls } from "@/components/ui";

export default function Audit() {
  const [action, setAction] = useState(""); const [actor, setActor] = useState("");
  const qs = new URLSearchParams({ ...(action ? { action } : {}), ...(actor ? { actor } : {}) }).toString();
  const q = useQuery({ queryKey: ["audit", qs], queryFn: () => api<any[]>(`/admin/audit${qs ? `?${qs}` : ""}`) });
  const csv = async () => { const r = await fetch(`/api/admin/audit.csv${qs ? `?${qs}` : ""}`, { credentials: "include" }); const u = URL.createObjectURL(await r.blob()); const a = document.createElement("a"); a.href = u; a.download = "hexaiq-audit-log.csv"; a.click(); URL.revokeObjectURL(u); };
  return (
    <Shell roles={["ADMIN", "SUPER_ADMIN"]} title="Audit log" actions={<Button onClick={csv}><Download className="h-4 w-4" aria-hidden />Download CSV</Button>}>
      <p className="mb-3 text-sm text-slate-400">Every sign-in and change made by your staff, recorded automatically. What was typed (for example passwords or candidate details) is never stored, only the action and the record it touched.</p>
      <div className="mb-3 flex flex-wrap gap-2">
        <input aria-label="Filter by action" className={inputCls + " !w-64"} placeholder="Filter by action, e.g. Edited" value={action} onChange={(e) => setAction(e.target.value)} />
        <input aria-label="Filter by person" className={inputCls + " !w-64"} placeholder="Filter by email" value={actor} onChange={(e) => setActor(e.target.value)} />
      </div>
      <Card className="overflow-x-auto">
        {!q.data ? <Spinner /> : q.data.length === 0 ? <p className="p-4 text-sm text-slate-400">Nothing recorded yet.</p> : (
          <table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="p-2.5">When</th><th>Who</th><th>Action</th><th>Record</th><th className="pr-2.5">Result</th></tr></thead>
            <tbody>{q.data.map((e) => (
              <tr key={e.id} className="border-b border-slate-900"><td className="whitespace-nowrap p-2.5 text-xs">{when(e.at)}</td><td className="text-xs">{e.actor}<span className="block text-slate-400">{(e.role || "").toLowerCase().replace("_", " ")}</span></td>
                <td>{e.action}</td><td className="font-mono text-[11px] text-slate-400">{Object.entries(e.target || {}).map(([k, v]) => `${k}: ${String(v).slice(0, 10)}`).join(" · ") || "—"}</td>
                <td className="pr-2.5"><Badge tone={e.status < 400 ? "teal" : "red"}>{e.status < 400 ? "done" : `refused ${e.status}`}</Badge></td></tr>))}</tbody></table>)}
      </Card>
    </Shell>
  );
}
