"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { clearDraft, loadDraft, saveDraft } from "@/lib/draft";
import clsx from "clsx";
import { AlertTriangle, Bot, Check, ChevronDown, ChevronRight, CloudOff, FileCode2, FileJson, FileText, Folder, Lightbulb, ListChecks, Loader2, Lock, Moon, PanelLeft, Play, Send, ShieldCheck, Sun, Terminal, Wifi, WifiOff, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { startMonitor } from "@/lib/monitor";
import { blobToDataUrl, startClips, type Clips } from "@/lib/clips";

const CLIP_TYPES = new Set(["phone_detected", "multiple_faces", "voice_detected", "face_missing", "identity_mismatch", "background_noise", "head_turning", "lip_movement"]);
import { CandidateLiveCall, ScreenShareGate, useScreenShare } from "@/components/live-call-candidate";
import { devtoolsSuspected, enterFullscreen, keyCounter, lockEscape, screensExtended, virtualCamera, watchScreens, watchTabs } from "@/lib/guard";
import { LANGS } from "@/lib/langs";
import { PROCTOR_AUDIO } from "@/lib/vision";
import { api, ApiError, clock, fmt, when } from "@/lib/api";
import { CodeEditor } from "@/components/code-editor";
import { useMe } from "@/components/shell";
import { VerificationNote } from "@/components/verification-note";
import { Alert, Badge, Button, Dialog, Field, inputCls, Markdown, ModeBadge, Spinner, Tabs, toast as pushToast } from "@/components/ui";

const EVENT_TYPES = ["code.saved", "ai.started", "ai.delta", "ai.completed", "ai.failed", "ai.rejected", "budget.updated", "budget.warning", "budget.exception",
  "run.queued", "run.completed", "build.passed", "stage.transitioning", "stage.changed", "deadline.expired", "session.submitted", "session.interrupted",
  "session.resumed", "score.ready", "review.updated", "prompt.draft_saved", "session.started", "live.requested", "attempt.stopped"];
const OUTCOME_TONE: Record<string, string> = { PASS: "teal", FAIL: "red", RUNTIME_ERROR: "red", TIMEOUT: "amber", OUTPUT_LIMIT: "amber", INVALID_OUTPUT: "red" };
const TREE: { folder?: string; files?: string[]; file?: string }[] = [{ folder: "src", files: ["src/solution.py"] }, { folder: "tests", files: ["tests/public_tests.json"] }, { file: "README.md" }, { file: "assessment.json" }];
// Module-level component: stable identity, so the explorer never remounts while typing.
function FileRow({ path, depth, active, onOpen, label }: { path: string; depth?: boolean; active: boolean; onOpen: (p: string) => void; label?: string }) {
  const Icon = path.endsWith(".py") ? FileCode2 : path.endsWith(".json") ? FileJson : FileText;
  return <button onClick={() => onOpen(path)} aria-current={active ? "true" : undefined} className={clsx("flex w-full items-center gap-1.5 py-0.5 pr-2 text-left", depth ? "pl-7" : "pl-3", active ? "bg-slate-700 text-slate-50" : "text-slate-300 hover:bg-slate-800")}>
    <Icon className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden />{label || path.split("/").pop()}</button>;
}
const ORIGIN_LABEL: Record<string, string> = { STARTER: "Starter", GENERATED: "Generated from your prompt", MANUAL: "Manual debug edit", MUTATED: "Debug defect injected by platform", PREPARED_VARIANT: "Prepared debug variant", RESTORED: "Restored" };

/** Advisory token analytics. Never blocks, never uses prompts, never changes marks. */
function TokenIntel({ ti }: { ti: any }) {
  const max = Math.max(1, ...ti.per_request.map((p: any) => p.processed));
  return (
    <div className="mt-2 space-y-2 rounded border border-slate-600 bg-slate-900 p-2 text-[11px] text-slate-300" data-testid="token-intel">
      <div className="grid grid-cols-3 gap-2 text-center"><div><div className="text-sm font-semibold text-slate-100 tabular-nums">{ti.input_tokens.toLocaleString()}</div>input</div><div><div className="text-sm font-semibold text-slate-100 tabular-nums">{ti.output_tokens.toLocaleString()}</div>output</div><div><div className="text-sm font-semibold text-slate-100 tabular-nums">{ti.processed_tokens.toLocaleString()}</div>total tokens</div></div>
      {ti.advisory_target ? (
        <div><div className="flex justify-between"><span>Advisory target</span><span className="tabular-nums">{ti.processed_tokens.toLocaleString()} / {ti.advisory_target.toLocaleString()} ({ti.advisory_progress_percent}%)</span></div>
          <div className="mt-1 h-1.5 overflow-hidden rounded bg-slate-700"><div className={ti.advisory_progress_percent > 100 ? "h-full bg-amber-400" : "h-full bg-sky-400"} style={{ width: `${Math.min(100, ti.advisory_progress_percent)}%` }} /></div></div>
      ) : <div className="text-slate-400">No advisory token target is set for this assessment.</div>}
      {ti.per_request.length > 0 && (
        <div><div className="mb-1 text-slate-400">Tokens per request (context sent + answer)</div>
          <div className="flex h-12 items-end gap-1" role="img" aria-label="Tokens per request">{ti.per_request.map((p: any) => (
            <div key={p.n} className="flex flex-1 flex-col justify-end" title={`Request ${p.n}: ${p.input.toLocaleString()} input + ${p.output.toLocaleString()} output`}>
              <div className="rounded-t bg-orange-400" style={{ height: `${(44 * p.output) / max}px` }} /><div className="bg-sky-500" style={{ height: `${(44 * p.input) / max}px` }} /></div>))}</div>
          <div className="mt-1 flex gap-3 text-slate-400"><span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-sky-500" />context sent</span><span><i className="mr-1 inline-block h-2 w-2 rounded-sm bg-orange-400" />answer</span>{ti.figures_are_estimates && <span>· estimates</span>}</div></div>
      )}
      {ti.advisory_notes.map((n: string) => <div key={n} className="rounded border border-amber-500/60 bg-amber-950 p-1.5 text-amber-100">{n}</div>)}
      <ul className="ml-4 list-disc text-slate-400">{ti.guidance.map((g: string) => <li key={g}>{g}</li>)}</ul>
      <div className="text-slate-500">{ti.label}</div>
    </div>
  );
}

export default function Workspace() {
  const { id } = useParams<{ id: string }>();
  return <WorkspaceView key={id} />;   // a fresh workspace per problem: editor, events and timers never leak between problems
}

const LIVE = ["ACTIVE", "TRANSITIONING", "INTERRUPTED"];
const TIPS = [
  "Write the whole requirement every time: inputs, the exact output shape and every rule.",
  "Name the entry point: solve(payload) returns the result.",
  "Spell out edge cases: empty input, duplicates, ties, boundaries such as “at or before”.",
  "When a test fails, add the missing rule to your full prompt instead of sending only the fix.",
];

function WorkspaceView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const qc = useQueryClient();
  useMe(["CANDIDATE"]);
  const sq = useQuery({ queryKey: ["session", id], queryFn: () => api(`/sessions/${id}`),
    refetchInterval: (q) => ((q.state.data as any)?.status === "TRANSITIONING" || (q.state.data as any)?.group?.round === "PREPARING" ? 4000 : false) });
  const mq = useQuery({ queryKey: ["messages", id], queryFn: () => api<any[]>(`/sessions/${id}/messages`) });
  const rq = useQuery({ queryKey: ["runs", id], queryFn: () => api<any[]>(`/sessions/${id}/runs`) });
  const nq = useQuery({ queryKey: ["snapshots", id], queryFn: () => api<any[]>(`/sessions/${id}/snapshots`) });
  const s = sq.data;

  const [code, setCode] = useState("");
  const codeRef = useRef(""); const revRef = useRef(0); const dirtyRef = useRef(false); const loadedRef = useRef(false); const forceLoad = useRef(false);
  const [saveState, setSaveState] = useState<"saved" | "saving" | "dirty" | "offline" | "conflict">("saved");
  const [conflict, setConflict] = useState<{ server_revision: number; server_content: string } | null>(null);
  const [conn, setConn] = useState<"connecting" | "live" | "polling" | "offline">("connecting");
  const seq = useRef(0);
  const [stream, setStream] = useState<{ id: string; text: string } | null>(null);
  const [notice, setNotice] = useState<{ tone: "info" | "warn" | "error" | "ok"; text: string } | null>(null);
  const [prompt, setPrompt] = useState("");
  const [preview, setPreview] = useState<any>(null);
  const [sending, setSending] = useState(false);
  const pendingKey = useRef<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [tab, setTab] = useState<"public" | "check" | "output" | "history">("public");
  const setToast = useCallback((t: { tone: "info" | "warn" | "ok"; text: string } | null) => { if (t) pushToast(t.text, t.tone, t.tone === "warn" ? 7000 : 4500); }, []);
  const [finishProblemOpen, setFinishProblemOpen] = useState(false);
  const [moving, setMoving] = useState<{ done: number; next: number | null; count: number } | null>(null);
  const roundBusy = null as null | { done: number; total: number };
  const [submitOpen, setSubmitOpen] = useState(false);
  const [buildOpen, setBuildOpen] = useState(false);
  const [reflection, setReflection] = useState({ what_failed: "", what_changed: "", regression_check: "" });
  const [fontSize, setFontSize] = useState(13);
  const [focus, setFocus] = useState(false);
  const [pane, setPane] = useState<"task" | "code" | "ai">("code");
  const [widths, setWidths] = useState({ left: 340, right: 400 });
  const [file, setFile] = useState("src/solution.py");
  const [openFiles, setOpenFiles] = useState(["src/solution.py"]);
  const [folders, setFolders] = useState<Record<string, boolean>>({ src: true, tests: true });
  const [theme, setTheme] = useState("light");
  const [needFullscreen, setNeedFullscreen] = useState(false);
  const [secondScreen, setSecondScreen] = useState(false);
  const [dupTab, setDupTab] = useState(false);
  const keys = useRef(keyCounter());
  const lastSent = useRef("");
  const camLive = useRef<boolean | null>(null);
  const [camStream, setCamStream] = useState<MediaStream | null>(null);   // shared with a proctor's live check
  const [liveNudge, setLiveNudge] = useState(0);
  const [now, setNow] = useState(Date.now());
  const offset = useRef(0);
  const chatEnd = useRef<HTMLDivElement>(null);
  const active = s?.status === "ACTIVE";

  // ---- server state -> editor
  useEffect(() => {
    if (!s) return;
    offset.current = Date.parse(s.server_time) - Date.now();
    if (s.status === "READY") { router.replace(`/session/${id}/preflight`); return; }
    if (["SUBMITTED", "EXPIRED", "SCORING", "REVIEW_REQUIRED", "COMPLETED"].includes(s.status)) {
      const live = s.group?.problems.find((p: any) => LIVE.includes(p.status));
      if (live) { router.replace(`/session/${live.id}`); return; }   // this problem is done; others are still open
      router.replace(`/session/${s.group ? s.group.problems[0].id : id}/result`); return;
    }
    if (!loadedRef.current || forceLoad.current || (!dirtyRef.current && s.code_revision > revRef.current)) {
      const first = !loadedRef.current;
      if (first) seq.current = s.last_event_seq;
      loadedRef.current = true; forceLoad.current = false;
      codeRef.current = s.code ?? ""; setCode(s.code ?? ""); revRef.current = s.code_revision; dirtyRef.current = false; setSaveState("saved");
      // Edits that never reached the server (network drop, browser crash, laptop restart) are journalled in this
      // browser against the revision they were based on; restore them only if the server has not moved on since.
      const j = first ? loadDraft<{ base: number; content: string }>(`code:${id}`) : null;
      if (j && j.base === s.code_revision && j.content !== (s.code ?? "") && s.stage === "DEBUG") {
        codeRef.current = j.content; setCode(j.content); dirtyRef.current = true; setSaveState("dirty");
        setNotice({ tone: "info", text: "Restored edits from this browser that had not been saved yet. They are being saved now." });
      } else if (j) clearDraft(`code:${id}`);
    }
    if (!s.active_request_id) setStream(null);
  }, [s, id, router]);

  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const remaining = s?.deadline_at ? (Date.parse(s.deadline_at) - (now + offset.current)) / 1000 : 0;
  useEffect(() => { if (active && s?.deadline_at && remaining <= 0) qc.invalidateQueries({ queryKey: ["session", id] }); }, [remaining <= 0, active]); // eslint-disable-line

  // Every 5 prompts: a reminder of how many are used and left.
  const alerted = useRef<number | null>(null);
  useEffect(() => {
    const used = s?.prompts?.used; if (used === undefined) return;
    if (alerted.current === null) { alerted.current = used; return; }
    if (used > alerted.current && used % 5 === 0) setToast({ tone: "warn", text: `You have used ${used} prompts — ${s.prompts.remaining} left. Keep each prompt complete: the assistant does not remember earlier prompts.` });
    alerted.current = used;
  }, [s?.prompts?.used]); // eslint-disable-line
  // Debug preparation runs in its own request; if one was cut off (reload, network, platform limit) this resumes it.
  const preparing = useRef(false);
  useEffect(() => {
    if (s?.status !== "TRANSITIONING" || preparing.current) return;
    preparing.current = true;
    const t = setTimeout(() => api(`/sessions/${id}/debug/prepare`, { body: {} }).then((st) => { qc.setQueryData(["session", id], st); forceLoad.current = true; })
      .catch(() => {}).finally(() => { preparing.current = false; qc.invalidateQueries({ queryKey: ["session", id] }); }), 1500);
    return () => { clearTimeout(t); };
  }, [s?.status, id, qc]);

  // ---- autosave with optimistic concurrency
  const save = useCallback(async (): Promise<boolean> => {
    if (!dirtyRef.current) return true;
    const sent = codeRef.current;
    setSaveState("saving");
    try {
      const r = await api(`/sessions/${id}/code`, { method: "PUT", body: { content: sent, expected_revision: revRef.current } });
      revRef.current = r.revision;
      if (codeRef.current === sent) { dirtyRef.current = false; setSaveState("saved"); clearDraft(`code:${id}`); } else setSaveState("dirty");
      return true;
    } catch (e) {
      const x = e as ApiError;
      if (x.code === "conflict") { setConflict({ server_revision: x.extra.server_revision, server_content: x.extra.server_content }); setSaveState("conflict"); }
      else if (x.status === 0) setSaveState("offline");
      else { setSaveState("dirty"); setNotice({ tone: "error", text: x.message }); qc.invalidateQueries({ queryKey: ["session", id] }); }
      return false;
    }
  }, [id, qc]);
  const stageRef = useRef("BUILD"); stageRef.current = s?.stage ?? "BUILD";
  // The editor also reports programmatic updates (an applied suggestion); only a real manual DEBUG edit is a change to save.
  const onEdit = (v: string) => { if (v === codeRef.current || stageRef.current !== "DEBUG") return; codeRef.current = v; setCode(v); dirtyRef.current = true; saveDraft(`code:${id}`, { base: revRef.current, content: v }); setSaveState((p) => (p === "conflict" ? p : "dirty")); };
  useEffect(() => { if (!dirtyRef.current || !active || saveState === "conflict") return; const t = setTimeout(save, 1200); return () => clearTimeout(t); }, [code, active, save, saveState]);
  useEffect(() => { if (saveState !== "offline") return; const t = setInterval(save, 5000); return () => clearInterval(t); }, [saveState, save]);
  const adopt = (content: string, revision: number) => { codeRef.current = content; setCode(content); revRef.current = revision; dirtyRef.current = false; setSaveState("saved"); setConflict(null); };

  // ---- live events (SSE with persisted ids; polling fallback reads the same events)
  const handle = useCallback((e: { seq: number; type: string; payload: any }) => {
    if (e.seq <= seq.current) return;
    seq.current = e.seq;
    const inv = (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }));
    switch (e.type) {
      case "live.requested": setLiveNudge((n) => n + 1); break;
      case "attempt.stopped": inv("session"); break;
      case "ai.delta": setStream((p) => ({ id: e.payload.request_id, text: (p && p.id === e.payload.request_id ? p.text : "") + e.payload.text })); break;
      case "ai.completed": {
        setStream(null); forceLoad.current = true; inv("messages", "session", "snapshots");
        const a = e.payload.applied;
        if (a && (a.added || a.removed)) setToast({ tone: "ok", text: `Code updated in the editor: +${a.added} −${a.removed} lines.` });
        else if (a) setToast({ tone: "info", text: "The generated code is the same as your current code." });
        else if (e.payload.truncated) setToast({ tone: "warn", text: "The answer was too long and was cut off before the code was complete, so nothing changed in the editor. This prompt is not counted. Send it again, or ask for a shorter solution." });
        else if (!e.payload.has_code) setToast({ tone: "warn", text: "No code came back for that prompt. Rewrite it with the full requirement and send it again." });
        break;
      }
      case "ai.failed": setStream(null); setNotice({ tone: e.payload.charged === false ? "warn" : "error", text: e.payload.message }); inv("messages", "session"); break;
      case "run.completed": setRunning(null); inv("runs", "session"); break;
      case "stage.changed": case "session.resumed": forceLoad.current = true; setRunning(null); inv("session", "snapshots", "runs"); break;
      case "budget.warning": if (e.payload.text) setNotice({ tone: "warn", text: e.payload.text }); inv("session"); break;
      case "code.saved": inv("snapshots"); break;
      case "ai.delta.noop": break;
      default: inv("session");
    }
  }, [id, qc]);
  useEffect(() => {
    if (!s || !loadedRef.current) return;
    let stopped = false; let poll: any; let es: EventSource | null = null;
    const startPolling = () => {
      if (stopped || poll) return;
      setConn("polling");
      api(`/sessions/${id}/integrity`, { body: { type: "reconnect", meta: {} } }).catch(() => {});
      poll = setInterval(async () => {
        try { const r = await api(`/sessions/${id}/events/poll?after=${seq.current}`); r.events.forEach(handle); setConn("polling"); } catch { setConn("offline"); }
      }, 2000);
    };
    try {
      es = new EventSource(`/api/sessions/${id}/events?after=${seq.current}`);
      es.onopen = () => setConn("live");
      EVENT_TYPES.forEach((t) => es!.addEventListener(t, (m) => handle(JSON.parse((m as MessageEvent).data))));
      es.onerror = () => { es?.close(); startPolling(); };
    } catch { startPolling(); }
    return () => { stopped = true; es?.close(); clearInterval(poll); };
  }, [!!s && loadedRef.current, id, handle]); // eslint-disable-line

  // ---- disclosed integrity signals (sizes only; never clipboard contents)
  useEffect(() => {
    if (!active) return;
    const post = (type: string) => api(`/sessions/${id}/integrity`, { body: { type, meta: {} } }).catch(() => {});
    const blur = () => post("focus_lost"), foc = () => post("focus_gained");
    window.addEventListener("blur", blur); window.addEventListener("focus", foc);
    return () => { window.removeEventListener("blur", blur); window.removeEventListener("focus", foc); };
  }, [active, id]);

  // ---- proctoring (only when the administrator enabled it and the candidate consented)
  const proctor = s?.proctoring;
  const clipsRef = useRef<Clips | null>(null);   // evidence clips: a rolling recording, uploaded only around a serious signal
  const report = useCallback(async (type: string, meta: Record<string, any> = {}) => {
    if (CLIP_TYPES.has(type)) clipsRef.current?.flag(type);
    try {
      const r = await api(`/sessions/${id}/integrity`, { body: { type, meta } });
      if (r.action === "submitted") { router.replace(`/session/${id}/result`); return; }
      if (r.violations) setNotice({ tone: r.action === "flagged" ? "error" : "warn", text: r.action === "flagged"
        ? `Monitoring: warning limit exceeded (${r.violations}). This session has been flagged for the evaluator.`
        : `Monitoring warning ${r.violations} of ${r.max_warnings}: ${({ phone_detected: "a mobile phone was detected", multiple_faces: "another person was in view", face_missing: "your face was not in view", camera_off: "your camera turned off" } as Record<string, string>)[type] || `stay in the assessment window${proctor?.fullscreen ? " and in full screen" : ""}`}.` });
    } catch { /* offline: the event is not counted */ }
  }, [id, router, proctor?.fullscreen]);
  useEffect(() => {
    if (!active || !proctor?.enabled) return;
    const vis = () => { if (document.hidden && proctor.tab_switch) report("tab_hidden"); };
    let outAt: number | null = null;
    const fs = () => {
      const out = !document.fullscreenElement; setNeedFullscreen(out);
      if (out) { outAt = Date.now(); report("fullscreen_exit"); }
      else { lockEscape(); if (outAt) { report("fullscreen_return", { seconds: Math.round((Date.now() - outAt) / 1000) }); outAt = null; } }
    };
    const menu = (e: Event) => e.preventDefault();   // no context menu (copy, inspect) inside a monitored attempt
    document.addEventListener("visibilitychange", vis);
    document.addEventListener("contextmenu", menu);
    if (proctor.fullscreen) { document.addEventListener("fullscreenchange", fs); setNeedFullscreen(!document.fullscreenElement); lockEscape(); }
    return () => { document.removeEventListener("visibilitychange", vis); document.removeEventListener("fullscreenchange", fs); document.removeEventListener("contextmenu", menu); };
  }, [active, proctor?.enabled, proctor?.tab_switch, proctor?.fullscreen, report]);

  // ---- second display, duplicate tab, developer tools, heartbeat (each backed by a server-side check)
  useEffect(() => {
    if (!active || !proctor?.enabled || !proctor.fullscreen) return;
    const ext = screensExtended();
    if (ext) { setSecondScreen(true); report("second_screen", { screens: 2 }); }
    return watchScreens((on) => { setSecondScreen(on); if (on) report("second_screen", { screens: 2 }); });
  }, [active, proctor?.enabled, proctor?.fullscreen, report]);
  useEffect(() => {
    if (!active || !proctor?.enabled) return;
    let told = false;
    return watchTabs(id, () => { setDupTab(true); if (!told) { told = true; report("multiple_tabs"); } });
  }, [active, proctor?.enabled, id, report]);
  useEffect(() => {
    if (!active || !proctor?.enabled) return;
    let was = false, lastTold = 0;
    const t = setInterval(() => {
      const now = devtoolsSuspected();
      if (now && !was && Date.now() - lastTold > 300_000) { lastTold = Date.now(); report("devtools_suspected"); }
      was = now;
    }, 2000);
    return () => clearInterval(t);
  }, [active, proctor?.enabled, report]);
  useEffect(() => {
    if (!active || !proctor?.enabled) return;
    const beat = () => api(`/sessions/${id}/heartbeat`, { body: { visible: !document.hidden, focused: document.hasFocus(),
      fullscreen: !!document.fullscreenElement, extended: screensExtended(), camera: camLive.current, devtools: devtoolsSuspected() } }).catch(() => {});
    beat();
    const t = setInterval(beat, 20_000);
    return () => clearInterval(t);
  }, [active, proctor?.enabled, id]);

  const camRef = useRef<HTMLVideoElement>(null);
  const [monitorStatus, setMonitorStatus] = useState("Starting camera…");
  useEffect(() => {
    const cam = !!(proctor?.webcam || proctor?.identity);   // identity re-checks need the camera even without webcam monitoring
    if (!active || !proctor?.enabled || !(cam || proctor.microphone)) return;
    let stream: MediaStream | null = null; let stopped = false;
    navigator.mediaDevices.getUserMedia({ video: cam, audio: !!proctor.microphone ? PROCTOR_AUDIO : false }).then((st) => {
      if (stopped) { st.getTracks().forEach((t) => t.stop()); return; }
      stream = st;
      setCamStream(st);
      if (camRef.current && cam) { camRef.current.srcObject = st; camRef.current.play().catch(() => {}); }
      if (cam) { camLive.current = true; const vc = virtualCamera(st); if (vc) report("virtual_camera", { label: vc }); }
      st.getTracks().forEach((t) => { t.onended = () => { if (t.kind === "video") camLive.current = false; if (!stopped) report(t.kind === "video" ? "camera_off" : "mic_off"); }; });
      if (camRef.current) stopMonitor = startMonitor({ sid: id, video: camRef.current, stream: st, camera: cam, identity: !!proctor.identity, mic: !!proctor.microphone,
        report: (type, meta) => report(type, meta), onStatus: setMonitorStatus });
    }).catch(() => { if (proctor.webcam || proctor.identity) report("camera_off"); if (proctor.microphone) report("mic_off"); });
    let stopMonitor: (() => void) | null = null;
    return () => { stopped = true; stopMonitor?.(); stream?.getTracks().forEach((t) => t.stop()); setCamStream(null); };
  }, [active, proctor?.enabled, proctor?.webcam, proctor?.microphone, report]);
  useEffect(() => {
    if (!camStream || !active || !proctor?.evidence_clips) return;
    clipsRef.current = startClips(camStream, async (video, type, seconds) => {
      try { await api(`/sessions/${id}/proctor/clip`, { body: { video: await blobToDataUrl(video), event_type: type, seconds } }); } catch { /* a lost clip is not retried */ }
    });
    return () => { clipsRef.current?.stop(); clipsRef.current = null; };
  }, [camStream, active, proctor?.evidence_clips, id]);
  const screenShare = useScreenShare(!!(proctor?.enabled && proctor?.screen_share), active, report);
  const sharedOnce = useRef(false);
  if (screenShare.stream) sharedOnce.current = true;

  // ---- AI request preview (free, deterministic)
  useEffect(() => {
    if (!active || prompt.trim().length < 4) { setPreview(null); return; }
    const t = setTimeout(async () => { try { await save(); setPreview(await api(`/sessions/${id}/ai/preview`, { body: { text: prompt } })); } catch (e) { setPreview({ error: (e as ApiError).message }); } }, 700);
    return () => clearTimeout(t);
  }, [prompt, active, id, save]);
  useEffect(() => { chatEnd.current?.scrollIntoView({ block: "end" }); }, [mq.data?.length, stream?.text]);

  const send = async () => {
    if (!(await save())) return;
    const key = pendingKey.current ?? crypto.randomUUID();
    pendingKey.current = key; setSending(true); setNotice(null);
    try {
      const kept = lastSent.current && prompt.startsWith(lastSent.current) ? lastSent.current.length : 0;
      const r = await api(`/sessions/${id}/ai/requests`, { body: { text: prompt, idempotency_key: key, keys: keys.current.value(), kept } });
      keys.current.reset(); lastSent.current = prompt;
      pendingKey.current = null; setPreview(null);   // the prompt stays in the box so the next one can extend it
      if (["RESERVED", "STREAMING"].includes(r.state)) setStream({ id: r.id, text: "" });
      qc.invalidateQueries({ queryKey: ["messages", id] }); qc.invalidateQueries({ queryKey: ["session", id] });
    } catch (e) {
      const x = e as ApiError;
      if (x.status !== 0) pendingKey.current = null; // on a network failure keep the key: retrying cannot double-charge
      setNotice({ tone: x.code === "prompts_exhausted" ? "warn" : "error", text: x.message + (x.status === 0 ? " Press Send again to retry safely." : "") });
      if (x.extra?.hints) setPreview((p: any) => ({ ...(p || {}), hints: x.extra.hints }));
    } finally { setSending(false); }
  };
  const runTests = async (kind: "PUBLIC" | "CHECK") => {
    if (!(await save())) return;
    setRunning(kind); setTab(kind === "PUBLIC" ? "public" : "check"); setNotice(null);
    try { await api(`/sessions/${id}/runs`, { body: { kind } }); qc.invalidateQueries({ queryKey: ["runs", id] }); }
    catch (e) { setRunning(null); setNotice({ tone: "error", text: (e as ApiError).message }); }
  };
  // Multi-problem: one problem at a time. Submitting (or finishing) this one opens the next on the same clock.
  const nextProblem = async (body: any) => {
    const idx = s?.group?.problem_index ?? 0, count = s?.group?.problem_count ?? 1;
    setMoving({ done: idx + 1, next: idx + 1 < count ? idx + 2 : null, count });   // shown at once: scoring the problem takes a few seconds
    const r = await api(`/sessions/${id}/submit`, { body });
    setMoving({ done: idx + 1, next: r.next ? idx + 2 : null, count });
    await new Promise((ok) => setTimeout(ok, 1400));   // a short, readable hand-over between problems
    router.replace(r.next ? `/session/${r.next}` : `/session/${s?.group?.problems[0].id || id}/result`);
  };
  const finishProblem = async () => {
    setFinishProblemOpen(false);
    if (!(await save())) return;
    try { await nextProblem({ reflection: s?.stage === "DEBUG" ? reflection : null }); }
    catch (e) { setMoving(null); setNotice({ tone: "error", text: (e as ApiError).message }); qc.invalidateQueries({ queryKey: ["session", id] }); }
  };
  const blockedCopy = (kind: "copy" | "cut" | "paste") => {
    if (kind === "paste") api(`/sessions/${id}/integrity`, { body: { type: "paste_blocked", meta: { target: "editor" } } }).catch(() => {});
    setToast({ tone: "warn", text: kind === "paste" ? "Pasting is switched off in the assessment." : "Copying code is switched off in the assessment." });
  };
  const blocked = (kind: "paste_blocked" | "drop_blocked") => (e: React.SyntheticEvent) => {
    e.preventDefault();
    api(`/sessions/${id}/integrity`, { body: { type: kind, meta: { target: "prompt" } } }).catch(() => {});
    setToast({ tone: "warn", text: "Pasting is switched off in the prompt box. Type your prompt; your last prompt stays in the box to build on." });
  };
  const submit = async () => {
    if (!(await save())) return;
    try {
      if (s?.group) {   // the whole assessment ends: this problem is submitted, any not reached are recorded as not attempted
        await api(`/sessions/${id}/finish-assessment`, { body: { reflection: s.stage === "DEBUG" ? reflection : null } });
        router.replace(`/session/${s.group.problems[0].id}/result`);
      } else { await api(`/sessions/${id}/submit`, { body: { reflection } }); router.replace(`/session/${id}/result`); }
    }
    catch (e) { setSubmitOpen(false); setNotice({ tone: "error", text: (e as ApiError).message }); }
  };

  const runs = rq.data || [];
  const lastPublic = useMemo(() => runs.find((r) => r.stage === s?.stage && r.status !== "QUEUED" && r.status !== "RUNNING"), [runs, s?.stage]);
  const lastCheck = useMemo(() => runs.find((r) => r.kind === "CHECK" && r.stage === s?.stage && r.status !== "QUEUED" && r.status !== "RUNNING"), [runs, s?.stage]);
  const drag = (side: "left" | "right") => (e: React.MouseEvent) => {
    const x0 = e.clientX, w0 = widths[side];
    const move = (m: MouseEvent) => setWidths((w) => ({ ...w, [side]: Math.max(240, Math.min(640, w0 + (side === "left" ? m.clientX - x0 : x0 - m.clientX))) }));
    const up = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up); };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };
  // Keyboard: focus a divider and use the arrow keys to resize its panel.
  const nudge = (side: "left" | "right") => (e: React.KeyboardEvent) => {
    const d = e.key === "ArrowLeft" ? -24 : e.key === "ArrowRight" ? 24 : 0;
    if (!d) return;
    e.preventDefault();
    setWidths((w) => ({ ...w, [side]: Math.max(240, Math.min(640, w[side] + (side === "left" ? d : -d))) }));
  };

  const lang = LANGS[s?.language || "python"] || LANGS.python;
  const mainName = lang.file;
  const openFile = (f: string) => { setOpenFiles((o) => (o.includes(f) ? o : [...o, f])); setFile(f); };
  const virtual: Record<string, string> = s ? {
    "README.md": s.challenge.statement_md,
    "tests/public_tests.json": JSON.stringify(s.challenge.public_tests.map((t: any) => ({ id: t.key, name: t.name, input: t.input, expected: t.expected })), null, 2),
    "assessment.json": JSON.stringify({ language: s.language, runtime: s.runtime_label, entrypoint: "solve(payload)", stage: s.stage, limits: { cpu_seconds: 2, wall_seconds: 4, memory_mb: 256, network: "disabled" },
      prompts: s.prompts, tests: "repeatable within the time limit" }, null, 2),
  } : {};
  if (!s || !loadedRef.current) return <div className="app-canvas grid h-screen place-items-center">{sq.error ? <Alert tone="error" className="m-6">{(sq.error as Error).message}</Alert> : <div className="w-72"><Spinner label="Opening your workspace…" /></div>}</div>;
  const build = s.stage === "BUILD";
  const pr = s.prompts as { limit: number; used: number; pending: number; remaining: number };
  const noPrompts = pr.remaining <= 0;
  const low = remaining < 300;
  const g = s.group;
  const frozen = build && s.build_passed;          // multi-problem: this problem's BUILD passed and waits for the debug round
  const needPrompt = build && pr.used + pr.pending === 0;
  const savedNote = (mq.data || []).find((m: any) => m.kind === "DRAFT" && m.role === "candidate") || null;
  const firstPromptToast = () => setToast({ tone: "warn", text: "Send your first prompt before running tests. In the BUILD stage your code comes from your prompts." });
  const SaveIcon = saveState === "saved" ? Check : saveState === "saving" ? Loader2 : saveState === "offline" ? CloudOff : AlertTriangle;
  const saveText = { saved: "Saved", saving: "Saving…", dirty: "Unsaved changes", offline: "Offline — not saved", conflict: "Conflict" }[saveState];

  const pct = Math.max(0, Math.min(1, remaining / Math.max(1, g?.total_s || s.time_limit_s)));
  const steps = build
    ? [["Prompt", pr.used > 0], ["Code", s.code_origin === "GENERATED" || s.code_revision > 1], ["Tests", !!lastPublic], ["Submit", !!s.build_passed]] as const
    : [["Read the failure", !!lastPublic], ["Fix by hand", s.code_origin === "MANUAL"], ["Tests pass", !!lastPublic?.all_passed], ["Finish", false]] as const;
  const generating = !!(stream || s.active_request_id);

  return (
    <main id="main" className={clsx("ws-light flex h-[100dvh] select-none flex-col bg-slate-950 text-slate-100", s.group && (s.group.problem_index > 0) && "problem-enter")}
      onCopyCapture={(e) => { if ((e.target as HTMLElement).id !== "prompt") { e.preventDefault(); blockedCopy("copy"); } }}
      onCutCapture={(e) => { if ((e.target as HTMLElement).id !== "prompt") { e.preventDefault(); blockedCopy("cut"); } }}
      onContextMenu={(e) => { if ((e.target as HTMLElement).id !== "prompt") e.preventDefault(); }}>
      {active && proctor?.enabled && ((proctor.fullscreen && needFullscreen) || secondScreen || dupTab) && (
        <div role="alertdialog" aria-modal="true" aria-labelledby="gate-title"
          className="fixed inset-0 z-[60] flex items-center justify-center bg-[#03050f]/95 p-6 backdrop-blur-sm">
          <div className="max-w-md rounded-2xl border border-amber-300/40 bg-slate-900 p-6 text-center shadow-2xl">
            <Lock className="mx-auto h-8 w-8 text-amber-200" aria-hidden />
            <h2 id="gate-title" className="mt-3 text-lg font-semibold text-slate-100">
              {secondScreen ? "Disconnect the second display" : dupTab ? "This attempt is open in another tab" : "Return to full screen to continue"}</h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-300">
              {secondScreen ? "More than one display is connected. Your workspace is paused until you unplug the extra monitor or projector. The timer keeps running."
                : dupTab ? "Keep the assessment in one tab only. Close the other tab, then continue here. This has been recorded for the evaluator."
                : "Your workspace is paused while you are outside full screen. The timer keeps running, and the time outside is recorded for the evaluator."}</p>
            {!secondScreen && (
              <Button variant="primary" className="mt-4" onClick={() => { if (dupTab) setDupTab(false); if (proctor.fullscreen && !document.fullscreenElement) enterFullscreen(); }}>
                {dupTab ? "I closed the other tab" : "Return to full screen"}</Button>
            )}
          </div>
        </div>
      )}
      {/* ---------- header ---------- */}
      <header className="relative flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-slate-800 bg-slate-900 px-3 py-2 text-sm">
        <span className="flex items-center gap-2 font-[family-name:var(--font-display)] text-[15px] font-semibold"><span className="grid h-6 w-6 place-items-center rounded-md bg-[linear-gradient(135deg,#2f49ff,#7f8dff)] text-[10px] font-bold">IQ</span><span className="hidden sm:inline">Hexa<span className="text-lime">IQ</span></span></span>
        <span className="hidden h-4 w-px bg-slate-700 sm:block" aria-hidden />
        <span className="max-w-[16rem] truncate text-slate-300" title={s.title}>{s.title}</span>
        <span className={clsx("inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-semibold", build ? "border-teal-400/35 bg-teal-500/15 text-teal-100" : "border-violet-400/40 bg-violet-400/15 text-violet-100")}>
          {build ? <Bot className="h-3 w-3" /> : <Lock className="h-3 w-3" />}{build ? "Build" : "Debug"} stage</span>
        {s.mode !== "LIVE" && <span className="hidden text-[11px] text-amber-300/90 md:inline" title="The assistant gives scripted, labelled answers in this environment.">{s.mode === "REPLAY" ? "demo assistant" : s.mode.toLowerCase()}</span>}
        <span className="ml-auto flex items-center gap-3">
          <span className={clsx("hidden items-center gap-1 text-xs lg:flex", saveState === "saved" ? "text-slate-500" : saveState === "saving" ? "text-slate-300" : "text-amber-300")} aria-live="polite">
            <SaveIcon className={clsx("h-3.5 w-3.5", saveState === "saving" && "animate-spin")} aria-hidden />{saveText} · rev {revRef.current}</span>
          {conn !== "live" && (
            <span className={clsx("flex items-center gap-1 text-xs", conn === "offline" ? "text-red-300" : "text-amber-300")} aria-live="polite">
              {conn === "offline" ? <WifiOff className="h-3.5 w-3.5" aria-hidden /> : <Wifi className="h-3.5 w-3.5" aria-hidden />}{{ connecting: "Connecting…", polling: "Reconnected (polling)", offline: "Reconnecting…" }[conn]}</span>)}
          <span data-testid="prompt-count" className={clsx("hidden rounded-md border px-2 py-1 text-xs tabular-nums sm:inline", noPrompts ? "border-amber-400/40 bg-amber-400/10 text-amber-100" : "border-slate-700 bg-slate-900 text-slate-300")} title="One accepted request to the assistant uses one prompt, whatever its length. Tests use none.">
            <b className="text-slate-50">{pr.remaining}</b> of {pr.limit} prompts left</span>
          <span role="timer" aria-label={`Time remaining for the whole assessment: ${clock(remaining)}`}
            className={clsx("relative flex items-center gap-2.5 rounded-xl border py-1 pl-1.5 pr-3 transition-colors duration-500",
              low ? "timer-low border-red-400/60 bg-red-500/15" : remaining < 900 ? "border-amber-400/40 bg-amber-400/10" : "border-slate-700 bg-slate-900")}>
            <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden className="-rotate-90">
              <circle cx="15" cy="15" r="12" fill="none" stroke="#283265" strokeWidth="3.5" />
              <circle cx="15" cy="15" r="12" fill="none" stroke={low ? "#ff5a6e" : remaining < 900 ? "#fbbf24" : "#d7f12c"} strokeWidth="3.5" strokeLinecap="round"
                strokeDasharray={`${75.4 * pct} 75.4`} className="transition-[stroke-dasharray,stroke] duration-1000 ease-linear" /></svg>
            <span className="flex flex-col leading-none">
              <span className={clsx("font-mono text-[17px] font-semibold tabular-nums", low ? "text-red-100" : "text-slate-50")}>{clock(remaining)}</span>
              <span className="mt-0.5 text-[10px] font-medium text-slate-400">{g ? "assessment time left" : "time left"}</span>
            </span></span>
          {g && active && <Button size="sm" onClick={() => setFinishProblemOpen(true)}>{s.stage === "DEBUG" ? "Submit problem" : "Finish problem"}…</Button>}
          <Button size="sm" variant="primary" disabled={!active && !g} reason="The session is not active" onClick={() => setSubmitOpen(true)} className="whitespace-nowrap">Finish assessment…</Button>
        </span>
        {generating && <span className="ai-sweep absolute inset-x-0 -bottom-px h-px" aria-hidden />}
      </header>
      {g && (
        <nav aria-label="Problems" className="flex items-center gap-1 overflow-x-auto border-b border-slate-800 bg-slate-900 px-3 py-2 text-sm">
          <ol className="flex items-center gap-1">
            {g.problems.map((p: any, i: number) => {
              const here = p.id === id, done = !here && !LIVE.includes(p.status) && p.status !== "READY", locked = p.status === "READY";
              return (
                <li key={p.id} className="flex items-center gap-1" aria-current={here ? "step" : undefined}>
                  {i > 0 && <span aria-hidden className={clsx("h-px w-6 transition-colors duration-500", done || here ? "bg-teal-400/60" : "bg-slate-700")} />}
                  <span className={clsx("flex items-center gap-2 rounded-lg px-2.5 py-1.5 transition-colors duration-300",
                    here ? "bg-slate-800 text-slate-50" : done ? "text-slate-300" : "text-slate-500")}>
                    <span className={clsx("grid h-5 w-5 place-items-center rounded-full text-[11px] font-semibold transition-colors duration-300",
                      done ? "bg-teal-500 text-white" : here ? "bg-lime text-ink" : "bg-slate-800 text-slate-400")}>
                      {done ? <Check className="h-3 w-3" aria-hidden /> : locked ? <Lock className="h-2.5 w-2.5" aria-hidden /> : i + 1}</span>
                    <span className="max-w-[12rem] truncate">{p.title}</span>
                    <span className="text-[11px] text-slate-500">{here ? (p.stage === "DEBUG" ? "debug" : p.status === "TRANSITIONING" ? "preparing debug" : "build") : done ? "submitted" : "locked"}</span>
                  </span>
                </li>);
            })}
          </ol>
        </nav>
      )}

      {(notice || conflict || s.status !== "ACTIVE" || roundBusy || frozen) && (
        <div className="space-y-2 border-b border-slate-800 bg-slate-900 px-3 py-2">
          {roundBusy && <Alert tone="info" title="Starting the debug round"><span className="inline-flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />Planting bugs in each passed solution: {roundBusy.done} of {roundBusy.total} ready. The clock is paused while this happens.</span></Alert>}
          {!roundBusy && s.status === "TRANSITIONING" && <Alert tone="ok" title="BUILD submitted — every official test passed"><span className="inline-flex items-center gap-2"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />Your BUILD code and marks are frozen. A small defect is being planted and checked for the DEBUG stage. The clock is paused while this happens.</span></Alert>}
          {frozen && s.status === "ACTIVE" && <Alert tone="ok" title="This problem's BUILD passed and is frozen">Every official test passed. {g.problems.some((p: any) => !p.build_passed && LIVE.includes(p.status)) ? "Move on to the next problem; when you are ready, start the debug round for all problems together." : "All problems have passed. Start the debug round when you are ready."}</Alert>}
          {s.status === "INTERRUPTED" && <Alert tone="warn" title="Session paused by the platform">{s.interruption_note}</Alert>}
          {conflict && (
            <Alert tone="warn" title="A newer version of your code exists on the server">
              <div className="mt-1 flex flex-wrap gap-2">
                <Button size="sm" onClick={() => adopt(conflict.server_content, conflict.server_revision)}>Load server version (rev {conflict.server_revision})</Button>
                <Button size="sm" onClick={() => { revRef.current = conflict.server_revision; setConflict(null); dirtyRef.current = true; setSaveState("dirty"); save(); }}>Keep my version and save it as a new revision</Button>
              </div>
            </Alert>
          )}
          {notice && <Alert tone={notice.tone}><div className="flex items-start justify-between gap-3"><span>{notice.text}</span><button className="shrink-0 text-xs underline" onClick={() => setNotice(null)}>Dismiss</button></div></Alert>}
        </div>
      )}

      <div className="border-b border-slate-800 bg-slate-900 lg:hidden"><Tabs dark label="Workspace panels" value={pane} onChange={setPane} tabs={[{ id: "task", label: "Problem" }, { id: "code", label: "Code & tests" }, { id: "ai", label: build ? "Assistant" : "Assistant (off)" }]} /></div>

      <div className="flex min-h-0 flex-1">
        {/* ---------- left: task ---------- */}
        {!focus && (
          <aside className={clsx("min-w-0 shrink-0 flex-col overflow-auto border-r border-slate-800 bg-slate-900 lg:flex", pane === "task" ? "flex w-full" : "hidden")} aria-label="Task">
            <div className="space-y-5 p-5">
              {s.stage === "DEBUG" && s.debug && (
                <div className="relative overflow-hidden rounded-xl border border-violet-400/35 bg-[linear-gradient(135deg,rgba(167,139,250,0.14),rgba(255,90,110,0.08))] p-3.5 text-sm">
                  <div className="flex items-center gap-2 font-semibold text-slate-50"><Lock className="h-4 w-4 text-violet-300" />Debug round — {s.debug.variant_label}</div>
                  <p className="mt-1.5 text-violet-100/90">{s.debug.note} {s.debug.public_failing_test ? <>Public test <b className="font-mono text-slate-50">{s.debug.public_failing_test}</b> currently fails.</> : <>A hidden test currently fails: use the problem&apos;s rules to work out which case is wrong.</>}</p>
                </div>
              )}
              <div>
                {g && <div className="mb-2 text-xs font-medium text-teal-300">Problem {g.problem_index + 1} of {g.problem_count}</div>}
                <Markdown text={s.challenge.statement_md} />
              </div>
              <div>
                <h2 className="mb-2 flex items-center gap-2 text-[13px] font-medium text-slate-300"><ListChecks className="h-4 w-4 text-slate-500" />Public tests</h2>
                <ul className="space-y-1.5">
                  {s.challenge.public_tests.map((t: any) => {
                    const r = lastPublic?.public?.find((x: any) => x.key === t.key);
                    return (
                      <li key={t.key} className="rounded-lg border border-slate-800 bg-slate-900/60 text-xs">
                        <details className="group">
                          <summary className="flex cursor-pointer list-none items-center gap-2 px-2.5 py-2">
                            <span className={clsx("h-2 w-2 shrink-0 rounded-full", !r ? "bg-slate-600" : r.outcome === "PASS" ? "bg-[#3ddc97]" : "bg-danger")} aria-label={!r ? "not run" : r.outcome === "PASS" ? "passing" : "failing"} />
                            <span className="font-mono font-semibold text-slate-200">{t.key}</span><span className="truncate text-slate-400">{t.name}</span>
                            <ChevronRight className="ml-auto h-3.5 w-3.5 shrink-0 text-slate-500 transition-transform group-open:rotate-90" /></summary>
                          <pre className="overflow-auto whitespace-pre-wrap break-all border-t border-slate-800 px-2.5 py-2 font-mono text-[11px] leading-relaxed text-slate-400"><span className="text-slate-500">in  </span>{JSON.stringify(t.input)}{"\n"}<span className="text-slate-500">out </span>{JSON.stringify(t.expected)}</pre>
                        </details>
                      </li>);
                  })}
                </ul>
              </div>
              <p className="text-xs leading-relaxed text-slate-500">Score: Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20. The number of prompts you use is reported separately and does not change the score.</p>
            </div>
          </aside>
        )}
        {!focus && <div role="separator" tabIndex={0} aria-orientation="vertical" aria-valuemin={240} aria-valuemax={640} aria-valuenow={widths.left} aria-label="Resize task panel (arrow keys)" onKeyDown={nudge("left")} onMouseDown={drag("left")} className="group relative hidden w-px cursor-col-resize bg-slate-800 lg:block"><span className="absolute inset-y-0 -left-1 -right-1 transition-colors group-hover:bg-teal-500/40" /></div>}
        <style>{`@media (min-width:1024px){aside[aria-label="Task"]{width:${widths.left}px!important}aside[aria-label="Assistant"]{width:${widths.right}px!important}}`}</style>

        {/* ---------- centre: editor + results ---------- */}
        <section className={clsx("min-w-0 flex-1 flex-col lg:flex", pane === "code" ? "flex" : "hidden")} aria-label="Code and tests">
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs">
            <button onClick={() => setFocus((v) => !v)} className="hidden rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-50 lg:block" title={focus ? "Show the side panels" : "Focus on the code"} aria-label={focus ? "Show the side panels" : "Focus on the code"}><PanelLeft className="h-4 w-4" /></button>
            <ol className="hidden items-center gap-1 md:flex" aria-label="Progress">
              {steps.map(([label, done], i) => (
                <li key={label} className="flex items-center gap-1">
                  {i > 0 && <span className={clsx("h-px w-4", done ? "bg-lime/60" : "bg-slate-700")} aria-hidden />}
                  <span className={clsx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 transition-colors", done ? "bg-lime/10 text-lime" : "text-slate-500")}>
                    {done ? <Check className="h-3 w-3" /> : <span className="h-1.5 w-1.5 rounded-full bg-slate-600" />}{label}</span>
                </li>))}
            </ol>
            <span className={clsx("ml-1 rounded-md border px-1.5 py-0.5 text-[11px] font-medium", frozen ? "border-lime/30 bg-lime/10 text-lime" : build ? "border-slate-700 text-slate-400" : "border-violet-400/35 bg-violet-400/10 text-violet-200")}>
              {frozen ? "Build passed — frozen" : build ? "Read-only — code comes from your prompts" : "Manual editing — assistant off"}</span>
            <div className="ml-auto flex flex-wrap items-center gap-1.5">
              <button className="flex items-center gap-1 rounded-md px-2 py-1 text-slate-400 hover:bg-slate-800 hover:text-slate-50" onClick={() => setTheme((t) => (t === "vs-dark" ? "light" : "vs-dark"))} title="Switch editor theme">{theme === "vs-dark" ? <Sun className="h-3.5 w-3.5" aria-hidden /> : <Moon className="h-3.5 w-3.5" aria-hidden />}<span className="hidden xl:inline">Theme</span></button>
              <Button size="sm" className={clsx(needPrompt && "opacity-50")} aria-disabled={needPrompt || undefined} disabled={!active || !!running} busy={running === "PUBLIC"} reason={!active ? "Session is not active" : "A run is in progress"} onClick={() => (needPrompt ? firstPromptToast() : runTests("PUBLIC"))}><Play className="h-3.5 w-3.5" aria-hidden />Run Tests</Button>
              {build && !frozen && <Button size="sm" variant="primary" className={clsx(needPrompt && "opacity-50")} aria-disabled={needPrompt || undefined} disabled={!active || !!running} busy={running === "CHECK"} reason={!active ? "Session is not active" : "A run is in progress"} onClick={() => (needPrompt ? firstPromptToast() : setBuildOpen(true))}><ShieldCheck className="h-3.5 w-3.5" aria-hidden />Submit BUILD</Button>}
            </div>
          </div>
          <div className="flex min-h-0 flex-[3] flex-col">
            <div role="tablist" aria-label="Open files" className="flex overflow-x-auto border-b border-slate-800 bg-slate-900 text-[12.5px]">
              {[["src/solution.py", mainName, FileCode2]].map(([f, name, Icon]: any) => (   /* the problem and public tests live in the left panel */
                <button key={f} role="tab" aria-selected={file === f} onClick={() => openFile(f)}
                  className={clsx("relative flex shrink-0 items-center gap-1.5 border-r border-slate-800 px-3.5 py-2 transition-colors", file === f ? "bg-slate-950 text-slate-50" : "text-slate-500 hover:text-slate-300")}>
                  {file === f && <span className="absolute inset-x-0 top-0 h-[2px] bg-[linear-gradient(90deg,#7f8dff,#d7f12c)]" aria-hidden />}
                  <Icon className={clsx("h-3.5 w-3.5", f === "src/solution.py" ? "text-teal-300" : "text-slate-500")} aria-hidden />{name}{f === "src/solution.py" && saveState !== "saved" ? <span className="text-amber-300"> ●</span> : ""}
                  {f !== "src/solution.py" && <span className="text-[10px] text-slate-500">read-only</span>}
                </button>))}
              <span className="ml-auto self-center px-3 text-[11px] text-slate-500">{ORIGIN_LABEL[s.code_origin] && !dirtyRef.current ? ORIGIN_LABEL[s.code_origin] : "Edited"} · {s.runtime_label || "Python"}</span>
            </div>
            <div className={clsx("relative min-h-0 flex-1", generating && "ai-sweep")}>
              {file === "src/solution.py" ? <CodeEditor value={code} onChange={onEdit} readOnly={!active || build} fontSize={fontSize} locked onBlocked={blockedCopy}
                onLargePaste={(chars, lines) => report("large_paste", { chars, lines, target: "editor" })} language={lang.monaco} path={`src/${mainName}`} theme={theme} />
                : <CodeEditor key={file} value={virtual[file] ?? ""} onChange={() => {}} readOnly locked onBlocked={blockedCopy} fontSize={fontSize} language={file.endsWith(".json") ? "json" : "markdown"} path={file} theme={theme} />}
              <AnimatePresence>{generating && (
                <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 6 }} className="pointer-events-none absolute bottom-3 right-4 flex items-center gap-2 rounded-full border border-lime/30 bg-slate-950/90 px-3 py-1.5 text-xs text-lime backdrop-blur">
                  <span className="flex gap-0.5">{[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 rounded-full bg-lime" style={{ animation: `signal 0.9s ${i * 0.15}s ease-in-out infinite` }} />)}</span>Writing code into the editor</motion.div>)}
              </AnimatePresence>
            </div>
          </div>
          <div className="flex min-h-0 flex-[2] flex-col border-t border-slate-800 bg-slate-900">
            <div className="flex items-center"><div className="min-w-0 flex-1"><Tabs dark label="Results" value={tab} onChange={setTab} tabs={[{ id: "public", label: "Test results" }, { id: "check", label: build ? "BUILD submission" : "Submission" }, { id: "output", label: <span className="inline-flex items-center gap-1.5"><Terminal className="h-3.5 w-3.5" />Output</span> }, { id: "history", label: "Revisions" }]} /></div>
              {lastPublic && !lastPublic.infra_error && <span className={clsx("mr-3 shrink-0 rounded-md px-2 py-0.5 text-[11px] font-semibold tabular-nums", lastPublic.public.every((t: any) => t.outcome === "PASS") ? "bg-[#3ddc97]/15 text-[#5ee6aa]" : "bg-danger/15 text-[#ff8a99]")}>{lastPublic.public.filter((t: any) => t.outcome === "PASS").length}/{lastPublic.public.length} public</span>}</div>
            <div role="tabpanel" className="relative min-h-0 flex-1 overflow-auto p-3 text-sm">
              {running && <div className="mb-3 overflow-hidden rounded-lg border border-slate-800 bg-slate-900/60"><div className="flex items-center gap-2 px-3 py-2 text-slate-300"><Loader2 className="h-4 w-4 animate-spin text-teal-300" aria-hidden />{running === "CHECK" ? "Running every official test in an isolated sandbox…" : "Running the public tests in an isolated sandbox…"}</div><div className="ai-sweep h-px" /></div>}
              {tab === "public" && (!lastPublic ? (
                <div className="flex h-full min-h-[120px] flex-col items-center justify-center gap-2 text-center text-slate-500"><Play className="h-6 w-6 text-slate-500" /><p>{needPrompt ? "Send your first prompt, then run the public tests to see detailed feedback." : "No run yet in this stage. Run the public tests to see detailed feedback."}</p></div>
              ) : lastPublic.infra_error ? <Alert tone="warn">{lastPublic.infra_error}</Alert> : (
                <motion.ul key={lastPublic.id} initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.04 } } }} className="space-y-1.5">
                  <li className="pb-1 text-xs text-slate-500">Code {lastPublic.code_sha} · {when(lastPublic.created_at)}</li>
                  {lastPublic.public.map((t: any) => (
                    <motion.li key={t.key} variants={{ hidden: { opacity: 0, x: -6 }, show: { opacity: 1, x: 0 } }} className={clsx("rounded-lg border bg-slate-900/60 px-3 py-2", t.outcome === "PASS" ? "border-slate-800" : "border-danger/30")}>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={clsx("grid h-5 w-5 place-items-center rounded-md", t.outcome === "PASS" ? "bg-[#3ddc97]/15 text-[#5ee6aa]" : "bg-danger/15 text-[#ff8a99]")}>{t.outcome === "PASS" ? <Check className="h-3 w-3" strokeWidth={3} /> : <X className="h-3 w-3" strokeWidth={3} />}</span>
                        <span className="font-mono font-medium text-slate-100">{t.key}</span><span className="text-slate-400">{t.name}</span>
                        {t.outcome !== "PASS" && <Badge tone={OUTCOME_TONE[t.outcome]}>{t.outcome.replace(/_/g, " ").toLowerCase()}</Badge>}
                        <span className="ml-auto font-mono text-[11px] text-slate-500">{t.duration_ms} ms</span></div>
                      {t.outcome !== "PASS" && (
                        <pre className="mt-2 overflow-auto whitespace-pre-wrap break-all rounded-md bg-slate-950 p-2.5 font-mono text-[11.5px] leading-relaxed text-slate-300"><span className="text-[#5ee6aa]">expected </span>{JSON.stringify(t.expected)}{"\n"}<span className="text-[#ff8a99]">actual   </span>{t.actual === null ? "(no valid result)" : JSON.stringify(t.actual)}{t.stderr ? <span className="text-slate-500">{`\n${t.stderr.trim().split("\n").slice(-3).join("\n")}`}</span> : ""}</pre>
                      )}
                    </motion.li>
                  ))}
                </motion.ul>
              ))}
              {tab === "check" && (!lastCheck ? <p className="text-slate-500">{build ? (g ? "“Submit BUILD” runs every official BUILD test. If all pass, this problem's DEBUG stage opens straight away; submitting it opens the next problem." : "“Submit BUILD” runs every official BUILD test. If any fail you keep working; if all pass, your BUILD is frozen and the DEBUG stage opens automatically.") : "Your BUILD submission passed. Use Run Tests while you repair the code, then Finish Assessment."}</p> : lastCheck.infra_error ? <Alert tone="warn">{lastCheck.infra_error}</Alert> : (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2"><Badge tone={lastCheck.all_passed ? "signal" : "amber"}>{lastCheck.all_passed ? "✓ all official tests pass" : "✗ not all tests pass — keep working and submit BUILD again"}</Badge><span className="text-xs text-slate-500">code {lastCheck.code_sha} · {when(lastCheck.created_at)}</span></div>
                  <div className="grid max-w-md grid-cols-2 gap-2">
                    {[["Public", lastCheck.public.filter((t: any) => t.outcome === "PASS").length, lastCheck.public.length], ["Hidden", lastCheck.hidden_aggregate.passed, lastCheck.hidden_aggregate.total]].map(([k, a, b]: any) => (
                      <div key={k} className="rounded-lg border border-slate-800 bg-slate-900/60 p-3"><div className="text-xs text-slate-500">{k}</div><div className="font-[family-name:var(--font-display)] text-2xl font-semibold tabular-nums text-slate-50">{a}<span className="text-base text-slate-500"> / {b}</span></div>
                        <div className="mt-2 h-1 overflow-hidden rounded-full bg-slate-800"><div className={a === b ? "h-full bg-lime" : "h-full bg-amber-400"} style={{ width: `${(100 * a) / Math.max(1, b)}%` }} /></div></div>))}
                  </div>
                  <p className="text-xs text-slate-500">Hidden test inputs, outputs and errors are never shown. Use the statement’s rules to reason about what is missing.</p>
                </div>
              ))}
              {tab === "output" && (!lastPublic || lastPublic.infra_error ? <p className="font-mono text-xs text-slate-500">$ waiting for a run…</p> : (
                <div className="space-y-2 font-mono text-xs">{lastPublic.public.map((t: any) => (
                  <div key={t.key}><div className="text-slate-500"><span className="text-lime">$</span> run {t.key}</div><pre className="overflow-auto whitespace-pre-wrap break-all rounded-md bg-slate-950 p-2.5 text-slate-300">{(t.stdout || "").trim() || "(no stdout)"}{t.stderr ? <span className="text-[#ff8a99]">{`\n--- stderr ---\n${t.stderr.trim()}`}</span> : ""}</pre></div>
                ))}</div>
              ))}
              {tab === "history" && (
                <ol className="relative space-y-1.5 border-l border-slate-800 pl-4">
                  {[...(nq.data || [])].reverse().map((sn) => (
                    <li key={sn.id} className="relative flex flex-wrap items-center gap-2 text-xs">
                      <span className={clsx("absolute -left-[21px] h-2.5 w-2.5 rounded-full border-2 border-slate-900", sn.origin === "GENERATED" ? "bg-teal-400" : sn.origin === "MUTATED" || sn.origin === "PREPARED_VARIANT" ? "bg-violet-400" : "bg-slate-500")} aria-hidden />
                      <span className="font-mono text-slate-200">rev {sn.revision}</span><span className="text-slate-300">{ORIGIN_LABEL[sn.origin]}</span>
                      <span className="text-slate-500">{sn.stage} · {when(sn.created_at)} · {sn.sha}</span>
                    </li>
                  ))}
                  <li className="pt-1 text-xs text-slate-500">History is a record for you and the evaluators. Earlier versions cannot be restored.</li>
                </ol>
              )}
            </div>
          </div>
        </section>

        {!focus && <div role="separator" tabIndex={0} aria-orientation="vertical" aria-valuemin={240} aria-valuemax={640} aria-valuenow={widths.right} aria-label="Resize assistant panel (arrow keys)" onKeyDown={nudge("right")} onMouseDown={drag("right")} className="group relative hidden w-px cursor-col-resize bg-slate-800 lg:block"><span className="absolute inset-y-0 -left-1 -right-1 transition-colors group-hover:bg-teal-500/40" /></div>}
        {/* ---------- right: assistant ---------- */}
        {!focus && (
          <aside className={clsx("min-w-0 shrink-0 flex-col bg-slate-900 lg:flex", pane === "ai" ? "flex w-full" : "hidden")} aria-label="Assistant">
            {proctor?.enabled && (proctor.webcam || proctor.identity) && <div className="flex items-center gap-2.5 border-b border-slate-800 px-3 py-2 text-[11px] text-slate-400"><video ref={camRef} muted playsInline className="h-12 w-16 rounded-md bg-black object-cover ring-1 ring-slate-700" aria-label="Your camera preview" />
              <span><span className="inline-flex items-center gap-1 font-medium text-slate-200"><span className="h-2 w-2 rounded-full bg-danger" style={{ animation: "signal 1.6s infinite" }} aria-hidden />Proctored</span><br /><span aria-live="polite">{monitorStatus}</span></span></div>}
            <div className="border-b border-slate-800 p-3.5 text-xs">
              <div className="flex items-center gap-2">
                <span className={clsx("grid h-7 w-7 place-items-center rounded-lg", build ? "bg-lime/15 text-lime" : "bg-slate-800 text-slate-500")}>{build ? <Bot className="h-4 w-4" /> : <Lock className="h-4 w-4" />}</span>
                <div className="leading-tight"><div className="text-[13px] font-semibold text-slate-50">{build ? "Assistant" : "Assistant switched off"}</div><div className="text-slate-500">{build ? "Writes code into the editor" : "Fix the bug by hand"}</div></div>
                <div className="ml-auto text-right leading-tight"><div className="font-[family-name:var(--font-display)] text-lg font-semibold tabular-nums text-slate-50">{pr.remaining}</div><div className="text-slate-500">of {pr.limit} left</div></div>
              </div>
              <div data-testid="prompt-meter" className="mt-3 h-1.5 w-full overflow-hidden rounded-full bg-slate-800" role="img" aria-label={`${pr.remaining} of ${pr.limit} prompts left`}>
                <motion.div className={pr.remaining <= Math.ceil(pr.limit * 0.1) ? "h-full bg-danger" : pr.remaining <= Math.ceil(pr.limit * 0.2) ? "h-full bg-amber-400" : "h-full bg-[linear-gradient(90deg,#2f49ff,#7f8dff)]"} animate={{ width: `${Math.min(100, (100 * (pr.used + pr.pending)) / Math.max(1, pr.limit))}%` }} transition={{ duration: 0.6 }} /></div>
              {build && !noPrompts && pr.remaining <= Math.ceil(pr.limit * 0.2) && <div role="status" className="mt-2 text-amber-200">Only {pr.remaining} prompt{pr.remaining === 1 ? "" : "s"} left. Make each request complete and specific.</div>}
              {build && noPrompts && <div role="alert" className="mt-2 rounded-lg border border-amber-400/40 bg-amber-400/10 p-2 text-amber-100">All {pr.limit} prompts are used. You can still run tests and submit.</div>}
            </div>
            <div className="min-h-0 flex-1 space-y-2.5 overflow-auto p-3.5 text-sm" aria-live="polite">
              {s.mode === "REPLAY" && <div className="rounded-lg border border-amber-400/25 bg-amber-400/[0.06] px-2.5 py-1.5 text-xs text-amber-200">Scripted replay assistant — not a live model. It reacts only to what your requests ask for.</div>}
              {!build && <div role="note" className="rounded-lg border border-violet-400/30 bg-violet-400/10 p-2.5 text-xs text-violet-100">The assistant is switched off in the DEBUG stage. Read the failing test, edit the code yourself, run the tests and submit.</div>}
              {!(mq.data || []).some((m: any) => m.kind !== "DRAFT") && !stream && build && (
                <div className="rounded-xl border border-dashed border-slate-700 p-4 text-[13px] text-slate-400">
                  <Bot className="mb-2 h-5 w-5 text-lime" />
                  <p>The assistant writes code straight into the editor. It does not reply in words, and it cannot see the problem statement or your earlier prompts.</p>
                  <p className="mt-2">Describe the complete requirement in each prompt. Run Tests becomes available after your first prompt.</p>
                </div>
              )}
              {(() => { let n = 0; return (mq.data || []).filter((m) => m.kind !== "DRAFT").map((m) => m.role === "candidate" ? (
                <motion.div key={m.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="rounded-xl border border-slate-700/80 bg-slate-900 p-3">
                  <div className="mb-1 flex items-center gap-2 text-[11px] text-slate-500"><span className="rounded bg-slate-800 px-1.5 py-px font-mono text-slate-300">#{++n}</span>Prompt{m.stage === "DEBUG" ? " · DEBUG" : ""}</div>
                  <div className="whitespace-pre-wrap break-words text-[13px] leading-relaxed text-slate-100">{m.text}</div>
                </motion.div>
              ) : (
                <motion.div key={m.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="-mt-1 flex items-center gap-1.5 px-1 text-xs">
                  {m.evidence?.applied ? <><Check className="h-3.5 w-3.5 text-lime" aria-hidden /><span className="text-slate-300">Code updated</span><span className="font-mono text-[#5ee6aa]">+{m.evidence.applied.added}</span><span className="font-mono text-[#ff8a99]">−{m.evidence.applied.removed}</span><span className="text-slate-500">rev {m.evidence.applied.revision}</span></>
                    : m.applied_revision ? <><Check className="h-3.5 w-3.5 text-lime" aria-hidden /><span className="text-slate-300">Code updated · rev {m.applied_revision}</span></>
                    : m.evidence?.late ? <span className="text-slate-500">Arrived after time expired — not applied.</span>
                    : m.evidence?.patch_error || !m.code_artifact ? <><AlertTriangle className="h-3.5 w-3.5 text-amber-300" aria-hidden /><span className="text-amber-200">No code applied. Rewrite the prompt with the full requirement.</span></>
                    : <span className="text-slate-500">Code generated (not applied).</span>}
                </motion.div>
              )); })()}
              {generating && (
                <div className="flex items-center gap-2 px-1 text-xs text-lime"><span className="flex gap-0.5">{[0, 1, 2].map((i) => <span key={i} className="h-1.5 w-1.5 rounded-full bg-lime" style={{ animation: `signal 0.9s ${i * 0.15}s ease-in-out infinite` }} />)}</span>Writing code into the editor…</div>
              )}
              <div ref={chatEnd} />
            </div>
            <div className="border-t border-slate-800 p-3.5">
              {build && !frozen && active && <VerificationNote sessionId={id} saved={savedNote} onPaste={blocked("paste_blocked")} />}
              {preview?.hints?.length > 0 && (
                <ul className="mb-2 space-y-1">{preview.hints.map((h: any) => (
                  <li key={h.id} className={clsx("flex gap-1.5 rounded-lg border p-1.5 text-xs", h.severity === "warn" ? "border-amber-400/35 bg-amber-400/[0.08] text-amber-100" : "border-sky-400/30 bg-sky-400/[0.07] text-sky-100")}><Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />{h.text}</li>
                ))}</ul>
              )}
              <label className="sr-only" htmlFor="prompt">Request to the assistant</label>
              <div className={clsx("rounded-xl border bg-slate-950 transition-[border-color,box-shadow] focus-within:border-teal-400 focus-within:shadow-[0_0_0_3px_rgba(68,88,247,0.25)]", generating ? "border-lime/40" : "border-slate-700")}>
                <textarea id="prompt" rows={5} value={prompt} onChange={(e) => setPrompt(e.target.value)} disabled={!active || !build} maxLength={8000}
                  onPaste={blocked("paste_blocked")} onDrop={blocked("drop_blocked")} onDragOver={(e) => e.preventDefault()}
                  onCompositionEnd={(e) => keys.current.onComposition(e)}
                  onKeyDown={(e) => { keys.current.onKeyDown(e); if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && prompt.trim() && !sending && !s.active_request_id && !noPrompts && !frozen) send(); }}
                  placeholder={!active ? "The session is read-only." : !build ? "The assistant is off in the DEBUG stage." : frozen ? "This problem's BUILD is submitted." : "Describe the complete requirement: inputs, output and every rule…"}
                  className="block w-full select-text resize-none rounded-t-xl bg-transparent p-3 text-[13px] leading-relaxed text-slate-100 placeholder:text-slate-500 focus:outline-none disabled:cursor-not-allowed short:h-[76px] short:p-2.5" />
                <div className="flex items-center gap-2 border-t border-slate-800 px-2.5 py-2">
                  <span className="text-[11px] text-slate-500">{prompt.length > 0 ? `${prompt.length.toLocaleString()} chars · ` : ""}1 prompt per send</span>
                  <span className="ml-auto hidden text-[11px] text-slate-500 sm:inline">Ctrl/⌘+Enter</span>
                  <Button variant="primary" size="sm" busy={sending} onClick={send}
                    disabled={!active || !build || frozen || !prompt.trim() || !!s.active_request_id || noPrompts}
                    reason={!active ? "Session is not active" : !build ? "The assistant is off in the DEBUG stage" : frozen ? "This problem's BUILD is submitted" : s.active_request_id ? "The assistant is still writing code" : noPrompts ? "All prompts are used" : "Type a request first"}>
                    <Send className="h-3.5 w-3.5" aria-hidden />Send</Button>
                </div>
              </div>
              {build && !frozen && (
                <div className="mt-2 space-y-1 text-[11px] leading-snug text-slate-500">
                  <p className="short:hidden"><b className="font-medium text-slate-300">Earlier prompts are not sent to the AI again.</b> Include the full requirement every time. Your last prompt stays in the box so you can extend it. Pasting is switched off.</p>
                  <details className="group"><summary className="flex cursor-pointer list-none items-center gap-1 text-slate-400 hover:text-slate-200"><ChevronRight className="h-3 w-3 transition-transform group-open:rotate-90" />Prompting tips<span className="hidden short:inline">: earlier prompts are not sent again, so include the full requirement</span></summary>
                    <ul className="ml-4 mt-1 list-disc space-y-0.5">{TIPS.map((t) => <li key={t}>{t}</li>)}</ul></details>
                </div>
              )}
              {preview?.error && <div className="mt-1 text-xs text-amber-300">{preview.error}</div>}
            </div>
          </aside>
        )}
      </div>

      <Dialog open={buildOpen} onClose={() => setBuildOpen(false)} title="Submit BUILD?">
        <div className="space-y-3 text-sm text-slate-300">
          <p>This runs every official BUILD test on your current code (revision {revRef.current}).</p>
          <ul className="ml-5 list-disc space-y-1 marker:text-slate-500"><li>If any test fails, nothing is frozen and you keep working.</li>
            {g ? <li>If all pass, this problem&apos;s code and BUILD marks are frozen. The debug round starts for all problems together when you choose <b className="text-slate-50">Start debug round</b>.</li>
              : <li>If all pass, your code and BUILD marks are frozen, and the DEBUG stage starts automatically: the assistant is switched off and you find and fix several planted bugs by hand (wrong operators, wrong output text and logic slips).</li>}</ul>
          {!savedNote && <VerificationNote variant="dialog" sessionId={id} saved={null} onPaste={blocked("paste_blocked")} />}
          <div className="flex justify-end gap-2 pt-1"><Button onClick={() => setBuildOpen(false)}>Keep working</Button><Button variant="primary" onClick={() => { setBuildOpen(false); runTests("CHECK"); }}>Submit BUILD</Button></div>
        </div>
      </Dialog>

      <Dialog open={submitOpen} onClose={() => setSubmitOpen(false)} title="Finish the assessment?">
        <div className="space-y-3 text-sm text-slate-300">
          {g ? <Alert tone="warn">This ends the whole assessment. Your saved code for this problem is submitted{g.problems.some((p: any) => p.status === "READY") ? `, and the ${g.problems.filter((p: any) => p.status === "READY").length} problem(s) you have not reached are recorded as not attempted` : ""}. You cannot come back.</Alert>
            : <Alert tone="warn">This is final. Your current saved code (revision {revRef.current}) will be evaluated and the workspace becomes read-only.{s.stage === "BUILD" && " Your BUILD has not passed yet, so the DEBUG stage will be marked as not reached. Use Submit BUILD first if you want to continue."}</Alert>}
          {s.stage === "DEBUG" && (<>
            <p className="text-xs text-slate-500">Optional reflection. It is shown to evaluators and is <b>not scored</b>.</p>
            <Field label="What was wrong with the code?"><input className={inputCls} value={reflection.what_failed} onChange={(e) => setReflection({ ...reflection, what_failed: e.target.value })} maxLength={1000} /></Field>
            <Field label="What did you change to fix it?"><input className={inputCls} value={reflection.what_changed} onChange={(e) => setReflection({ ...reflection, what_changed: e.target.value })} maxLength={1000} /></Field>
            <Field label="How did you check the fix works? (for example, which test now passes)"><input className={inputCls} value={reflection.regression_check} onChange={(e) => setReflection({ ...reflection, regression_check: e.target.value })} maxLength={1000} /></Field>
          </>)}
          <div className="flex justify-end gap-2 pt-1"><Button onClick={() => setSubmitOpen(false)}>Keep working</Button><Button variant="danger" onClick={submit}>Finish and submit</Button></div>
        </div>
      </Dialog>

      {g && (
        <Dialog open={finishProblemOpen} onClose={() => setFinishProblemOpen(false)} title={s.stage === "DEBUG" ? `Submit problem ${g.problem_index + 1}?` : `Finish problem ${g.problem_index + 1}?`}>
          <div className="space-y-3 text-sm text-slate-300">
            {s.stage === "DEBUG"
              ? <p>Your repaired code is submitted for this problem.</p>
              : <Alert tone="warn">Your BUILD has not passed every official test, so this problem is submitted as it is and its debug round is skipped. To get the debug round, pass Submit BUILD first.</Alert>}
            <p>{g.problem_index + 1 < g.problem_count ? `Problem ${g.problem_index + 2} of ${g.problem_count} opens next. The timer keeps running for the whole assessment, and you cannot return to this problem.` : "This is the last problem, so the assessment ends."}</p>
            {s.stage === "DEBUG" && (<>
              <p className="text-xs text-slate-500">Optional reflection, shown to evaluators and <b>not scored</b>.</p>
              <Field label="What was wrong with the code?"><input className={inputCls} value={reflection.what_failed} onChange={(e) => setReflection({ ...reflection, what_failed: e.target.value })} maxLength={1000} /></Field>
              <Field label="What did you change to fix it?"><input className={inputCls} value={reflection.what_changed} onChange={(e) => setReflection({ ...reflection, what_changed: e.target.value })} maxLength={1000} /></Field>
            </>)}
            <div className="flex justify-end gap-2 pt-1"><Button onClick={() => setFinishProblemOpen(false)}>Keep working</Button>
              <Button variant="primary" onClick={finishProblem}>{g.problem_index + 1 < g.problem_count ? "Submit and go to the next problem" : "Submit and finish"}</Button></div>
          </div>
        </Dialog>
      )}
      <AnimatePresence>{moving && (
        <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }}
          className="fixed inset-0 z-50 grid place-items-center bg-slate-950/85 backdrop-blur-sm" role="status" aria-live="assertive">
          <div className="flex flex-col items-center text-center">
            <div className="done-mark grid h-16 w-16 place-items-center rounded-full bg-teal-400/10 ring-1 ring-teal-300/30"><Check className="h-8 w-8 text-teal-300" aria-hidden /></div>
            <p className="done-rise mt-5 text-xl font-semibold text-slate-50">Problem {moving.done} submitted</p>
            <p className="done-rise mt-2 text-sm text-slate-400 [animation-delay:150ms]">{moving.next ? `Opening problem ${moving.next} of ${moving.count}…` : "Finishing your assessment…"}</p>
            <div className="mt-5 flex gap-1.5">{Array.from({ length: moving.count }, (_, i) => (
              <span key={i} className={clsx("h-1.5 w-8 rounded-full transition-colors duration-700", i < moving.done ? "bg-teal-400" : "bg-slate-700")} />))}</div>
          </div>
        </motion.div>)}
      </AnimatePresence>
      {screenShare.needed && <ScreenShareGate share={screenShare.share} error={screenShare.error} first={!sharedOnce.current} />}
      <CandidateLiveCall sid={id} enabled={active && !!proctor?.enabled && !!proctor?.webcam} camera={camStream} screen={screenShare.stream} nudge={liveNudge} />
    </main>
  );
}
