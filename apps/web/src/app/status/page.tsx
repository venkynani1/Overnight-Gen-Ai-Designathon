"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { Logo } from "@/components/brand";
import { LegalLinks } from "@/components/legal/legal-page";
import { api } from "@/lib/api";

const TONE: Record<string, [string, string]> = { operational: ["#0d7a4f", "Working"], degraded: ["#9a6200", "Degraded"], outage: ["#b3261e", "Not working"] };
const bar = (u: number | null) => (u === null ? "#d9dcec" : u >= 99.5 ? "#13a36b" : u >= 95 ? "#e0a100" : "#d1453b");

export default function Status() {
  const q = useQuery({ queryKey: ["status"], queryFn: () => api("/status"), refetchInterval: 60_000 });
  const d = q.data;
  return (
    <div className="min-h-full bg-[#f6f7fb] text-[#1d2340]">
      <main id="main" className="mx-auto max-w-3xl px-5 py-10">
        <Link href="/"><Logo size="sm" /></Link>
        <h1 className="mt-8 text-3xl font-semibold text-[#11163a]">HexaIQ status</h1>
        {!d ? <p className="mt-6">Checking…</p> : (<>
          <p className={`mt-4 rounded-lg px-4 py-3 font-medium ${d.overall === "operational" ? "bg-[#e3f6ec] text-[#0b5e3c]" : "bg-[#fff4d6] text-[#6b4a00]"}`} role="status">
            {d.overall === "operational" ? "All core services are working." : "Some services are degraded. Assessments in progress keep their time."}</p>
          <ul className="mt-6 divide-y divide-[#e3e6f2] rounded-xl border border-[#e3e6f2] bg-white">{d.components.map((c: any) => (
            <li key={c.name} className="flex items-start justify-between gap-4 px-4 py-3"><div><div className="font-medium text-[#11163a]">{c.name}</div><div className="text-sm text-[#4a5280]">{c.detail}</div></div>
              <span className="flex shrink-0 items-center gap-2 text-sm font-medium" style={{ color: TONE[c.state][0] }}><span aria-hidden className="h-2.5 w-2.5 rounded-full" style={{ background: TONE[c.state][0] }} />{TONE[c.state][1]}</span></li>))}</ul>
          <h2 className="mt-8 text-lg font-semibold text-[#11163a]">Uptime</h2>
          <dl className="mt-2 grid grid-cols-3 gap-3">{[["Last 24 hours", d.uptime["24h"]], ["Last 7 days", d.uptime["7d"]], ["Last 30 days", d.uptime["30d"]]].map(([k, v]) => (
            <div key={k} className="rounded-xl border border-[#e3e6f2] bg-white p-3"><dt className="text-sm text-[#4a5280]">{k}</dt><dd className="text-2xl font-semibold tabular-nums text-[#11163a]">{v === null ? "—" : `${v}%`}</dd></div>))}</dl>
          <div className="mt-4" role="img" aria-label="Daily uptime for the last 30 days">
            <div className="flex h-10 items-end gap-[3px]">{d.history.map((h: any) => <span key={h.day} title={`${h.day}: ${h.uptime === null ? "no checks" : `${h.uptime}% of ${h.checks} checks`}`} className="flex-1 rounded-sm" style={{ height: h.uptime === null ? "30%" : "100%", background: bar(h.uptime) }} />)}</div>
            <div className="mt-1 flex justify-between text-xs text-[#4a5280]"><span>30 days ago</span><span>Today</span></div>
          </div>
          <p className="mt-4 text-sm text-[#4a5280]">{d.method} Our target is {d.target}% monthly; see <Link className="text-[#3346c8] underline" href="/sla">service levels</Link>.</p>
          {d.incidents.length > 0 && (<><h2 className="mt-8 text-lg font-semibold text-[#11163a]">Recent problems</h2>
            <ul className="mt-2 space-y-1 text-sm">{d.incidents.map((i: any) => <li key={i.at}>{new Date(i.at).toLocaleString()}: {Object.entries(i.components).map(([k, v]) => `${k} ${v}`).join(", ")}</li>)}</ul></>)}
          <p className="mt-6 text-xs text-[#4a5280]">Checked {new Date(d.checked_at).toLocaleString()}. This page refreshes every minute.</p>
        </>)}
        <LegalLinks className="mt-10 text-sm text-[#3346c8]" />
      </main>
    </div>
  );
}
