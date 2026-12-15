"use client";
/* Live proctoring wall: every attempt in one assessment as a tile, sorted by risk, updated by a server-sent event
   stream (falls back to polling). Only high-severity signals raise an alert, once per student and signal per 5 min. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AlertTriangle, Bell, Circle, ExternalLink, Video } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Shell } from "@/components/shell";
import { ProctorLiveCall } from "@/components/live-call-proctor";
import { Alert, Badge, Button, Card, Dialog, Spinner, Tabs, inputCls, toast } from "@/components/ui";

type Tile = { session_id: string; candidate: string; status: string; stage: string; online: boolean; last_seen: string | null;
  high: number; medium: number; low: number; risk_score: number; risk_level: "high" | "medium" | "low";
  last_signal: string | null; last_signal_at: string | null; review: string | null };
type Summary = { total: number; active: number; online: number; high: number; medium: number; unreviewed_high: number };

const SIGNAL: Record<string, string> = { phone_detected: "Phone", multiple_faces: "Another person", second_screen: "Second display", monitoring_silent: "Monitoring silent",
  virtual_camera: "Virtual camera", multiple_tabs: "Second tab", camera_off: "Camera off", tab_hidden: "Left the tab", fullscreen_exit: "Left full screen",
  face_missing: "No face", large_paste: "Large paste", large_edit: "Large edit", prompt_not_typed: "Prompt not typed", devtools_suspected: "Developer tools",
  mic_off: "Microphone off", looking_away: "Looking away", looking_down: "Looking down", eyes_off_screen: "Eyes off the screen", head_turning: "Head turning away repeatedly", lip_movement: "Mouth moving (talking)", voice_detected: "Talking", background_noise: "Background noise", room_scan_issue: "Room scan issue", monitoring_degraded: "Checks not running", focus_lost: "Lost focus", identity_mismatch: "Face does not match",
  screen_share_stopped: "Stopped screen sharing", stopped_by_proctor: "Stopped by proctor", live_evidence: "Live check evidence" };
const RISK_TONE = { high: "red", medium: "amber", low: "slate" } as const;
const ago = (iso: string | null) => { if (!iso) return "never"; const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000)); return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`; };

function useWall(aid: string) {
  const [tiles, setTiles] = useState<Map<string, Tile>>(new Map());
  const [summary, setSummary] = useState<Summary | null>(null);
  const [mode, setMode] = useState<"live" | "polling" | "connecting">("connecting");
  const [alerts, setAlerts] = useState<{ session_id: string; type: string; at: string }[]>([]);
  useEffect(() => {
    if (!aid) return;
    let stop = false, poll: ReturnType<typeof setInterval> | null = null;
    setTiles(new Map()); setSummary(null); setAlerts([]); setMode("connecting");
    const loadAll = async () => {
      try { const d = await api<{ tiles: Tile[]; summary: Summary }>(`/assessments/${aid}/live`); if (!stop) { setTiles(new Map(d.tiles.map((t) => [t.session_id, t]))); setSummary(d.summary); } }
      catch { /* keep the last view */ }
    };
    const es = new EventSource(`/api/assessments/${aid}/live/stream`, { withCredentials: true });
    let errors = 0;
    es.addEventListener("wall", (e) => {
      errors = 0; setMode("live");
      const d = JSON.parse((e as MessageEvent).data);
      setTiles((prev) => { const next = d.full ? new Map<string, Tile>() : new Map(prev); d.tiles.forEach((t: Tile) => next.set(t.session_id, t)); return next; });
      setSummary(d.summary);
      if (d.alerts?.length) {
        setAlerts((a) => [...d.alerts, ...a].slice(0, 50));
        d.alerts.forEach((al: any) => {
          toast(`${SIGNAL[al.type] || al.type}: high-severity signal`, "warn", 6000);
          try { if ("Notification" in window && Notification.permission === "granted") new Notification("HexaIQ: high-severity signal", { body: SIGNAL[al.type] || al.type, tag: `${al.session_id}:${al.type}` }); } catch { /* not supported */ }
        });
      }
    });
    es.onerror = () => {
      errors++;
      if (errors >= 3 && !poll) {   // the stream keeps failing (proxy or network): poll every 5 s instead
        es.close(); setMode("polling"); loadAll(); poll = setInterval(loadAll, 5000);
      }
    };
    return () => { stop = true; es.close(); if (poll) clearInterval(poll); };
  }, [aid]);
  const order = { high: 0, medium: 1, low: 2 };
  const list = useMemo(() => [...tiles.values()].sort((a, b) =>
    Number(a.review === "dismissed" || a.review === "reviewed") - Number(b.review === "dismissed" || b.review === "reviewed")
    || order[a.risk_level] - order[b.risk_level] || b.risk_score - a.risk_score || a.candidate.localeCompare(b.candidate)), [tiles]); // eslint-disable-line
  return { list, summary, mode, alerts, patch: (sid: string, p: Partial<Tile>) => setTiles((m) => { const n = new Map(m); const t = n.get(sid); if (t) n.set(sid, { ...t, ...p }); return n; }) };
}

function ReviewDialog({ tile, live, onClose, onDone, onJoin }: { tile: Tile | null; live: boolean; onClose: () => void; onDone: (review: string | null) => void; onJoin: (t: Tile) => void }) {
  const [note, setNote] = useState(""); const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => setNote(""), [tile?.session_id]);
  if (!tile) return null;
  const act = async (action: string) => {
    setBusy(action);
    try { const r = await api<{ review: string | null }>(`/review/sessions/${tile.session_id}/integrity-review`, { body: { action, note: note || null } }); onDone(r.review); toast("Saved to the audit log"); onClose(); }
    catch { toast("Could not save. Try again.", "error"); } finally { setBusy(null); }
  };
  return (
    <Dialog open onClose={onClose} title={tile.candidate}>
      <div className="space-y-3 text-sm">
        <div className="flex flex-wrap gap-2"><Badge tone={RISK_TONE[tile.risk_level]}>{tile.risk_level} risk · {tile.risk_score}</Badge><Badge tone="red">{tile.high} high</Badge><Badge tone="amber">{tile.medium} medium</Badge><Badge tone="slate">{tile.low} low</Badge></div>
        <p className="text-slate-300">Last signal: {tile.last_signal ? `${SIGNAL[tile.last_signal] || tile.last_signal}, ${ago(tile.last_signal_at)}` : "none"}. Page last reported {ago(tile.last_seen)}.</p>
        {live && tile.status === "ACTIVE" && <div className="rounded-lg border border-violet-400/30 bg-violet-500/10 p-3">
          <p className="text-violet-100">Join a live check to see the candidate&apos;s camera and screen, talk to them, ask them to show the room, save stills and, with evidence, stop the attempt with a note.</p>
          <Button variant="primary" className="mt-2" onClick={() => onJoin(tile)}><Video className="h-4 w-4" />Join live check</Button></div>}
        <Link href={`/review/session/${tile.session_id}`} target="_blank" className="inline-flex items-center gap-1 text-teal-200 underline">Open evidence (stills and timeline)<ExternalLink className="h-3.5 w-3.5" aria-hidden /></Link>
        <label className="block"><span className="mb-1 block text-slate-400">Note for the record (optional)</span>
          <textarea className={inputCls} rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What you saw and why" /></label>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" busy={busy === "reviewed"} onClick={() => act("reviewed")}>Mark reviewed</Button>
          <Button busy={busy === "dismissed"} onClick={() => act("dismissed")}>Dismiss as normal</Button>
          <Button variant="danger" busy={busy === "escalated"} onClick={() => act("escalated")}>Escalate</Button>
          {tile.review && <Button variant="ghost" busy={busy === "reopened"} onClick={() => act("reopened")}>Reopen</Button>}
        </div>
      </div>
    </Dialog>
  );
}

export default function LiveWall() {
  const as = useQuery({ queryKey: ["assessments"], queryFn: () => api<any[]>("/assessments") });
  const list = (as.data || []).filter((a) => !a.is_synthetic && !a.archived);
  const [aid, setAid] = useState("");
  useEffect(() => {
    if (aid || !list.length) return;
    const want = new URLSearchParams(window.location.search).get("assessment");   // from an alert email or the bell
    setAid((list.find((a) => a.id === want) || list.find((a) => a.proctoring?.enabled) || list[0]).id);
  }, [list.length]); // eslint-disable-line
  const current = list.find((a) => a.id === aid);
  const [calling, setCalling] = useState<Tile | null>(null);
  const [notify, setNotify] = useState<string>("default");
  useEffect(() => { try { setNotify("Notification" in window ? Notification.permission : "unsupported"); } catch { setNotify("unsupported"); } }, []);
  const wall = useWall(aid);
  const [filter, setFilter] = useState<"all" | "attention" | "offline">("attention");
  const [open, setOpen] = useState<Tile | null>(null);
  const qc = useQueryClient();
  const shown = wall.list.filter((t) => filter === "all" ? true : filter === "offline" ? t.status === "ACTIVE" && !t.online : t.risk_level !== "low" && t.review !== "dismissed" && t.review !== "reviewed");
  const s = wall.summary;
  return (
    <Shell roles={["ADMIN", "EVALUATOR"]} title="Live proctoring">
      {as.isLoading ? <Spinner /> : !list.length ? <Card className="p-8 text-center text-sm text-slate-400">No assessments yet.</Card> : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <label className="min-w-[16rem] flex-1"><span className="sr-only">Assessment</span>
              <select className={inputCls} value={aid} onChange={(e) => setAid(e.target.value)}>{list.map((a) => <option key={a.id} value={a.id}>{a.title} · {a.sessions} candidate(s){a.proctoring?.enabled ? "" : " · not proctored"}</option>)}</select></label>
            <span className={clsx("inline-flex items-center gap-1.5 text-xs", wall.mode === "live" ? "text-lime" : "text-slate-400")} role="status">
              <Circle className={clsx("h-2.5 w-2.5", wall.mode === "live" ? "fill-current" : "")} aria-hidden />{wall.mode === "live" ? "Live" : wall.mode === "polling" ? "Updating every 5 s" : "Connecting…"}</span>
            {notify === "default" && <button className="inline-flex items-center gap-1 text-xs text-teal-200 underline" onClick={async () => setNotify(await Notification.requestPermission())}><Bell className="h-3.5 w-3.5" aria-hidden />Turn on desktop alerts</button>}
          </div>
          {s && <div className="grid grid-cols-2 gap-3 md:grid-cols-5">{[["In this assessment", s.total], ["Working now", s.active], ["Page reporting", s.online], ["High risk", s.high], ["High, not reviewed", s.unreviewed_high]].map(([k, v]) => (
            <Card key={k as string} className="p-3"><div className="text-xs text-slate-400">{k}</div><div className={clsx("font-display text-2xl tabular-nums", k === "High, not reviewed" && Number(v) > 0 ? "text-red-300" : "text-slate-50")}>{v}</div></Card>))}</div>}
          {wall.alerts.length > 0 && <Alert tone="warn" title="Recent high-severity signals">
            <ul className="mt-1 space-y-0.5">{wall.alerts.slice(0, 5).map((al, i) => { const t = wall.list.find((x) => x.session_id === al.session_id);
              return <li key={i}><button className="underline" onClick={() => t && setOpen(t)}>{t?.candidate || "A candidate"}</button>: {SIGNAL[al.type] || al.type}, {ago(al.at)}</li>; })}</ul></Alert>}
          <Tabs label="Show" value={filter} onChange={setFilter} tabs={[{ id: "attention", label: "Needs attention" }, { id: "offline", label: "Page not reporting" }, { id: "all", label: `Everyone (${wall.list.length})` }]} />
          {!s ? <Spinner label="Connecting to the live feed…" /> : shown.length === 0 ? (
            <Card className="p-8 text-center text-sm text-slate-400">{filter === "attention" ? "Nothing needs attention right now. Medium and high risk attempts appear here as signals arrive." : filter === "offline" ? "Every working candidate's page is reporting." : "No attempts yet."}</Card>
          ) : (
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">{shown.map((t) => (
              <li key={t.session_id}>
                <button onClick={() => setOpen(t)} className={clsx("w-full rounded-[10px] border bg-slate-900 p-3 text-left transition-colors hover:bg-slate-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-teal-400",
                  t.risk_level === "high" ? "border-red-500/70" : t.risk_level === "medium" ? "border-amber-500/60" : "border-slate-800", t.review === "dismissed" || t.review === "reviewed" ? "opacity-60" : "")}>
                  <div className="flex items-center justify-between gap-2"><span className="truncate font-medium text-slate-100">{t.candidate}</span>
                    <span title={t.online ? "Page reporting" : "Page not reporting"} className={clsx("h-2 w-2 shrink-0 rounded-full", t.online ? "bg-lime" : t.status === "ACTIVE" ? "bg-red-400" : "bg-slate-600")} /></div>
                  <div className="mt-1 flex items-center gap-1.5 text-xs"><Badge tone={RISK_TONE[t.risk_level]}>{t.risk_level}</Badge><span className="tabular-nums text-slate-400">{t.high}/{t.medium}/{t.low}</span>
                    {t.review && <Badge tone={t.review === "escalated" ? "red" : "slate"}>{t.review}</Badge>}</div>
                  <div className="mt-1.5 truncate text-xs text-slate-400">{t.last_signal ? <><AlertTriangle className="mr-1 inline h-3 w-3" aria-hidden />{SIGNAL[t.last_signal] || t.last_signal} · {ago(t.last_signal_at)}</> : t.status === "ACTIVE" ? "Working, no signals" : t.status.toLowerCase().replace("_", " ")}</div>
                </button></li>))}</ul>)}
          <p className="text-xs text-slate-500">Counts are high / medium / low signals. Signals are evidence for a person to review; nothing here changes a score. When an attempt turns high risk, the person who created the assessment also gets an alert (the bell at the top, and an email).</p>
        </div>)}
      <ReviewDialog tile={open} live={!!(current?.proctoring?.enabled && current?.proctoring?.webcam)} onClose={() => setOpen(null)} onJoin={(t) => { setOpen(null); setCalling(t); }}
        onDone={(review) => { if (open) wall.patch(open.session_id, { review }); qc.invalidateQueries({ queryKey: ["assessment"] }); }} />
      {calling && <ProctorLiveCall sid={calling.session_id} candidate={calling.candidate} onClose={() => setCalling(null)} onStopped={() => wall.patch(calling.session_id, { status: "SUBMITTED" })} />}
    </Shell>
  );
}
