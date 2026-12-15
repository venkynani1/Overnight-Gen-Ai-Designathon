"use client";
/* Alerts for staff: for example, an attempt in an assessment you created turned high risk. Checked every 30 s. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

type A = { id: string; title: string; body: string; read: boolean; created_at: string; assessment_id: string | null; session_id: string | null };

export function AlertsBell() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["alerts"], queryFn: () => api<{ unread: number; alerts: A[] }>("/alerts"), refetchInterval: 30_000 });
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const seen = useRef<number | null>(null);
  useEffect(() => {   // a desktop notice for new alerts, when the admin allowed them on the live page
    const n = q.data?.unread ?? 0;
    if (seen.current !== null && n > seen.current && q.data?.alerts[0]) {
      try { if ("Notification" in window && Notification.permission === "granted") new Notification(q.data.alerts[0].title, { body: q.data.alerts[0].body.slice(0, 180), tag: q.data.alerts[0].id }); } catch { /* not supported */ }
    }
    seen.current = n;
  }, [q.data]);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", off);
    return () => document.removeEventListener("mousedown", off);
  }, [open]);
  const readAll = async () => { await api("/alerts/read", { body: {} }).catch(() => null); qc.invalidateQueries({ queryKey: ["alerts"] }); };
  const n = q.data?.unread ?? 0;
  return (
    <div className="relative" ref={box}>
      <button onClick={() => setOpen(!open)} className="relative grid h-9 w-9 place-items-center rounded-md border border-slate-700 text-slate-300 hover:bg-slate-800" aria-label={`Alerts${n ? `, ${n} unread` : ""}`} aria-expanded={open}>
        <Bell className="h-4 w-4" aria-hidden />
        {n > 0 && <span className="absolute -right-1.5 -top-1.5 grid h-5 min-w-5 place-items-center rounded-full bg-red-500 px-1 text-[11px] font-semibold text-white">{n > 9 ? "9+" : n}</span>}
      </button>
      {open && (
        <div className="absolute right-0 z-40 mt-2 w-[22rem] max-w-[90vw] rounded-lg border border-slate-700 bg-slate-900 shadow-xl">
          <div className="flex items-center justify-between border-b border-slate-800 px-3 py-2 text-sm font-semibold text-slate-100">Alerts
            {n > 0 && <button onClick={readAll} className="text-xs font-normal text-teal-200 underline">Mark all read</button>}</div>
          <ul className="max-h-[24rem] overflow-auto">{(q.data?.alerts || []).length === 0 ? <li className="p-4 text-sm text-slate-400">No alerts. You are told here (and by email) when an attempt in an assessment you created turns high risk.</li> :
            q.data!.alerts.map((a) => (
              <li key={a.id} className={clsx("border-b border-slate-800 px-3 py-2.5 text-sm", !a.read && "bg-red-500/5")}>
                <div className="flex items-start gap-2">{!a.read && <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-red-400" />}
                  <div className="min-w-0"><div className="font-medium text-slate-100">{a.title}</div><p className="mt-0.5 text-xs text-slate-400">{a.body}</p>
                    <div className="mt-1.5 flex gap-3 text-xs">{a.assessment_id && <Link className="text-teal-200 underline" href={`/admin/live?assessment=${a.assessment_id}`} onClick={() => { api("/alerts/read", { body: { ids: [a.id] } }).catch(() => null); setOpen(false); }}>Open live view</Link>}
                      {a.session_id && <Link className="text-teal-200 underline" href={`/review/session/${a.session_id}`}>Evidence</Link>}
                      <span className="text-slate-500">{new Date(a.created_at).toLocaleString()}</span></div></div></div>
              </li>))}</ul>
        </div>)}
    </div>
  );
}
