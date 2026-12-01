"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AlertTriangle, Check, ChevronDown, ChevronRight, CloudOff, FileCode2, FileJson, FileText, Folder, Lightbulb, Loader2, Maximize2, Minimize2, Moon, Play, Send, ShieldCheck, Sun, Wifi, WifiOff, X } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { startMonitor } from "@/lib/monitor";
import { LANGS } from "@/lib/langs";
import { api, ApiError, clock, fmt, when } from "@/lib/api";
import { CodeEditor } from "@/components/code-editor";
import { DiffView } from "@/components/diff-view";
import { useMe } from "@/components/shell";
import { Alert, Badge, Button, Dialog, Field, inputCls, Markdown, ModeBadge, Spinner, Tabs } from "@/components/ui";

const EVENT_TYPES = ["code.saved", "ai.started", "ai.delta", "ai.completed", "ai.failed", "ai.rejected", "budget.updated", "budget.warning", "budget.exception",
  "run.queued", "run.completed", "build.passed", "stage.transitioning", "stage.changed", "deadline.expired", "session.submitted", "session.interrupted",
  "session.resumed", "score.ready", "review.updated", "prompt.draft_saved", "session.started"];
const OUTCOME_TONE: Record<string, string> = { PASS: "teal", FAIL: "red", RUNTIME_ERROR: "red", TIMEOUT: "amber", OUTPUT_LIMIT: "amber", INVALID_OUTPUT: "red" };
const TREE: { folder?: string; files?: string[]; file?: string }[] = [{ folder: "src", files: ["src/solution.py"] }, { folder: "tests", files: ["tests/public_tests.json"] }, { file: "README.md" }, { file: "assessment.json" }];
// Module-level component: stable identity, so the explorer never remounts while typing.
function FileRow({ path, depth, active, onOpen, label }: { path: string; depth?: boolean; active: boolean; onOpen: (p: string) => void; label?: string }) {
  const Icon = path.endsWith(".py") ? FileCode2 : path.endsWith(".json") ? FileJson : FileText;
  return <button onClick={() => onOpen(path)} aria-current={active ? "true" : undefined} className={clsx("flex w-full items-center gap-1.5 py-0.5 pr-2 text-left", depth ? "pl-7" : "pl-3", active ? "bg-slate-700 text-white" : "text-slate-300 hover:bg-slate-800")}>
    <Icon className="h-3.5 w-3.5 shrink-0 text-slate-400" aria-hidden />{label || path.split("/").pop()}</button>;
}
const ORIGIN_LABEL: Record<string, string> = { STARTER: "Starter", GENERATED: "AI suggestion applied", MANUAL: "Manual debug edit", MUTATED: "Debug defect injected by platform", PREPARED_VARIANT: "Prepared debug variant", RESTORED: "Restored" };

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
  const router = useRouter();
  const qc = useQueryClient();
  useMe(["CANDIDATE"]);
  const sq = useQuery({ queryKey: ["session", id], queryFn: () => api(`/sessions/${id}`) });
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
  const [showCtx, setShowCtx] = useState(false);
  const [sending, setSending] = useState(false);
  const pendingKey = useRef<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const [tab, setTab] = useState<"public" | "check" | "output" | "history">("public");
  const [diffMsg, setDiffMsg] = useState<any>(null);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [buildOpen, setBuildOpen] = useState(false);
  const [discarded, setDiscarded] = useState<string[]>([]);
  const [showIntel, setShowIntel] = useState(false);
  const [reflection, setReflection] = useState({ what_failed: "", what_changed: "", regression_check: "" });
  const [fontSize, setFontSize] = useState(13);
  const [focus, setFocus] = useState(false);
  const [pane, setPane] = useState<"task" | "code" | "ai">("code");
  const [widths, setWidths] = useState({ left: 340, right: 400 });
  const [file, setFile] = useState("src/solution.py");
  const [openFiles, setOpenFiles] = useState(["src/solution.py"]);
  const [folders, setFolders] = useState<Record<string, boolean>>({ src: true, tests: true });
  const [theme, setTheme] = useState("vs-dark");
  const [needFullscreen, setNeedFullscreen] = useState(false);
  const [now, setNow] = useState(Date.now());
  const offset = useRef(0);
  const chatEnd = useRef<HTMLDivElement>(null);
  const active = s?.status === "ACTIVE";

  // ---- server state -> editor
  useEffect(() => {
    if (!s) return;
    offset.current = Date.parse(s.server_time) - Date.now();
    if (s.status === "READY") { router.replace(`/session/${id}/preflight`); return; }
    if (["SUBMITTED", "EXPIRED", "SCORING", "REVIEW_REQUIRED", "COMPLETED"].includes(s.status)) { router.replace(`/session/${id}/result`); return; }
    if (!loadedRef.current || forceLoad.current || (!dirtyRef.current && s.code_revision > revRef.current)) {
      if (!loadedRef.current) seq.current = s.last_event_seq;
      loadedRef.current = true; forceLoad.current = false;
      codeRef.current = s.code ?? ""; setCode(s.code ?? ""); revRef.current = s.code_revision; dirtyRef.current = false; setSaveState("saved");
    }
    if (!s.active_request_id) setStream(null);
  }, [s, id, router]);

  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const remaining = s?.deadline_at ? (Date.parse(s.deadline_at) - (now + offset.current)) / 1000 : 0;
  useEffect(() => { if (active && s?.deadline_at && remaining <= 0) qc.invalidateQueries({ queryKey: ["session", id] }); }, [remaining <= 0, active]); // eslint-disable-line

  // ---- autosave with optimistic concurrency
  const save = useCallback(async (): Promise<boolean> => {
    if (!dirtyRef.current) return true;
    const sent = codeRef.current;
    setSaveState("saving");
    try {
      const r = await api(`/sessions/${id}/code`, { method: "PUT", body: { content: sent, expected_revision: revRef.current } });
      revRef.current = r.revision;
      if (codeRef.current === sent) { dirtyRef.current = false; setSaveState("saved"); } else setSaveState("dirty");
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
  const onEdit = (v: string) => { if (v === codeRef.current || stageRef.current !== "DEBUG") return; codeRef.current = v; setCode(v); dirtyRef.current = true; setSaveState((p) => (p === "conflict" ? p : "dirty")); };
  useEffect(() => { if (!dirtyRef.current || !active || saveState === "conflict") return; const t = setTimeout(save, 1200); return () => clearTimeout(t); }, [code, active, save, saveState]);
  useEffect(() => { if (saveState !== "offline") return; const t = setInterval(save, 5000); return () => clearInterval(t); }, [saveState, save]);
  const adopt = (content: string, revision: number) => { codeRef.current = content; setCode(content); revRef.current = revision; dirtyRef.current = false; setSaveState("saved"); setConflict(null); };

  // ---- live events (SSE with persisted ids; polling fallback reads the same events)
  const handle = useCallback((e: { seq: number; type: string; payload: any }) => {
    if (e.seq <= seq.current) return;
    seq.current = e.seq;
    const inv = (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k, id] }));
    switch (e.type) {
      case "ai.delta": setStream((p) => ({ id: e.payload.request_id, text: (p && p.id === e.payload.request_id ? p.text : "") + e.payload.text })); break;
      case "ai.completed": setStream(null); inv("messages", "session"); break;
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
  const report = useCallback(async (type: string, meta: Record<string, any> = {}) => {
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
    const fs = () => { const out = !document.fullscreenElement; setNeedFullscreen(out); if (out) report("fullscreen_exit"); };
    document.addEventListener("visibilitychange", vis);
    if (proctor.fullscreen) { document.addEventListener("fullscreenchange", fs); setNeedFullscreen(!document.fullscreenElement); }
    return () => { document.removeEventListener("visibilitychange", vis); document.removeEventListener("fullscreenchange", fs); };
  }, [active, proctor?.enabled, proctor?.tab_switch, proctor?.fullscreen, report]);

  const camRef = useRef<HTMLVideoElement>(null);
  const [monitorStatus, setMonitorStatus] = useState("Starting camera…");
  useEffect(() => {
    if (!active || !proctor?.enabled || !(proctor.webcam || proctor.microphone)) return;
    let stream: MediaStream | null = null; let stopped = false;
    navigator.mediaDevices.getUserMedia({ video: !!proctor.webcam, audio: !!proctor.microphone }).then((st) => {
      if (stopped) { st.getTracks().forEach((t) => t.stop()); return; }
      stream = st;
      if (camRef.current && proctor.webcam) { camRef.current.srcObject = st; camRef.current.play().catch(() => {}); }
      st.getTracks().forEach((t) => { t.onended = () => { if (!stopped) report(t.kind === "video" ? "camera_off" : "mic_off"); }; });
      if (camRef.current) stopMonitor = startMonitor({ sid: id, video: camRef.current, stream: st, camera: !!proctor.webcam, mic: !!proctor.microphone,
        report: (type, meta) => report(type, meta), onStatus: setMonitorStatus });
    }).catch(() => { if (proctor.webcam) report("camera_off"); if (proctor.microphone) report("mic_off"); });
    let stopMonitor: (() => void) | null = null;
    return () => { stopped = true; stopMonitor?.(); stream?.getTracks().forEach((t) => t.stop()); };
  }, [active, proctor?.enabled, proctor?.webcam, proctor?.microphone, report]);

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
      const r = await api(`/sessions/${id}/ai/requests`, { body: { text: prompt, idempotency_key: key } });
      pendingKey.current = null; setPrompt(""); setPreview(null);
      if (["RESERVED", "STREAMING"].includes(r.state)) setStream({ id: r.id, text: "" });
      qc.invalidateQueries({ queryKey: ["messages", id] }); qc.invalidateQueries({ queryKey: ["session", id] });
    } catch (e) {
      const x = e as ApiError;
      if (x.status !== 0) pendingKey.current = null; // on a network failure keep the key: retrying cannot double-charge
      setNotice({ tone: x.code === "prompts_exhausted" ? "warn" : "error", text: x.message + (x.status === 0 ? " Press Send again to retry safely." : "") });
      if (x.extra?.hints) setPreview((p: any) => ({ ...(p || {}), hints: x.extra.hints }));
    } finally { setSending(false); }
  };
  const saveDraft = async () => {
    try { await api(`/sessions/${id}/drafts`, { body: { text: prompt } }); setPrompt(""); setPreview(null); qc.invalidateQueries({ queryKey: ["messages", id] }); setNotice({ tone: "ok", text: "Verification note saved. It was not sent to the assistant and used no prompt. You can replace it until your BUILD solution passes." }); }
    catch (e) { setNotice({ tone: "error", text: (e as ApiError).message }); }
  };
  const runTests = async (kind: "PUBLIC" | "CHECK") => {
    if (!(await save())) return;
    setRunning(kind); setTab(kind === "PUBLIC" ? "public" : "check"); setNotice(null);
    try { await api(`/sessions/${id}/runs`, { body: { kind } }); qc.invalidateQueries({ queryKey: ["runs", id] }); }
    catch (e) { setRunning(null); setNotice({ tone: "error", text: (e as ApiError).message }); }
  };
  const applyProposal = async () => {
    if (!(await save())) return;
    try { const r = await api(`/sessions/${id}/apply`, { body: { message_id: diffMsg.id, expected_revision: revRef.current } }); adopt(r.content, r.revision); setDiffMsg(null); qc.invalidateQueries({ queryKey: ["messages", id] }); qc.invalidateQueries({ queryKey: ["snapshots", id] }); }
    catch (e) { setNotice({ tone: "error", text: (e as ApiError).message }); setDiffMsg(null); }
  };
  const blocked = (kind: "paste_blocked" | "drop_blocked") => (e: React.SyntheticEvent) => {
    e.preventDefault();
    api(`/sessions/${id}/integrity`, { body: { type: kind, meta: { target: "prompt" } } }).catch(() => {});
    setNotice({ tone: "warn", text: "Pasting and dropping text into the prompt box is switched off. Please type your prompt." });
  };
  const submit = async () => {
    if (!(await save())) return;
    try { await api(`/sessions/${id}/submit`, { body: { reflection } }); router.replace(`/session/${id}/result`); }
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

  const lang = LANGS[s?.language || "python"] || LANGS.python;
  const mainName = lang.file;
  const openFile = (f: string) => { setOpenFiles((o) => (o.includes(f) ? o : [...o, f])); setFile(f); };
  const virtual: Record<string, string> = s ? {
    "README.md": s.challenge.statement_md,
    "tests/public_tests.json": JSON.stringify(s.challenge.public_tests.map((t: any) => ({ id: t.key, name: t.name, input: t.input, expected: t.expected })), null, 2),
    "assessment.json": JSON.stringify({ language: s.language, runtime: s.runtime_label, entrypoint: "solve(payload)", stage: s.stage, limits: { cpu_seconds: 2, wall_seconds: 4, memory_mb: 256, network: "disabled" },
      prompts: s.prompts, tests: "repeatable within the time limit" }, null, 2),
  } : {};
  if (!s || !loadedRef.current) return sq.error ? <Alert tone="error" className="m-6">{(sq.error as Error).message}</Alert> : <Spinner label="Loading workspace…" />;
  const build = s.stage === "BUILD";
  const pr = s.prompts as { limit: number; used: number; pending: number; remaining: number };
  const noPrompts = pr.remaining <= 0;
  const low = remaining < 300;
  const SaveIcon = saveState === "saved" ? Check : saveState === "saving" ? Loader2 : saveState === "offline" ? CloudOff : AlertTriangle;
  const saveText = { saved: "Saved", saving: "Saving…", dirty: "Unsaved changes", offline: "Offline — not saved", conflict: "Conflict" }[saveState];

  return (
    <div className="flex h-screen flex-col bg-slate-900 text-slate-100">
      {/* ---------- header ---------- */}
      <header className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-slate-700 bg-slate-950 px-3 py-2 text-sm">
        <span className="font-bold">Hexa<span className="text-teal-400">IQ</span></span>
        <span className="max-w-[16rem] truncate text-slate-300" title={s.title}>{s.title}</span>
        <Badge tone={s.stage === "BUILD" ? "blue" : "violet"}>{s.stage} stage</Badge>
        {s.mode !== "LIVE" && <span className="text-[11px] text-amber-300" title="The assistant gives scripted, labelled answers in this environment.">{s.mode === "REPLAY" ? "demo assistant" : s.mode.toLowerCase()}</span>}
        <span className={clsx("ml-auto flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-base tabular-nums", low ? "bg-red-900 text-red-100" : "text-slate-100")} role="timer" aria-label="Time remaining">
          {low && <AlertTriangle className="h-4 w-4" aria-hidden />}{clock(remaining)}<span className="font-sans text-xs text-slate-400">left</span>
        </span>
        <span className={clsx("flex items-center gap-1 text-xs", saveState === "saved" ? "text-slate-400" : saveState === "saving" ? "text-slate-300" : "text-amber-300")} aria-live="polite">
          <SaveIcon className={clsx("h-3.5 w-3.5", saveState === "saving" && "animate-spin")} aria-hidden />{saveText} · rev {revRef.current}
        </span>
        <span data-testid="prompt-count" className={clsx("rounded px-2 py-0.5 text-xs tabular-nums", noPrompts ? "bg-amber-900 text-amber-100" : "bg-slate-800 text-slate-200")} title="One accepted request to the assistant uses one prompt, whatever its length. Tests, applying a suggestion and the verification note use none.">
          <b>{pr.remaining}</b> of {pr.limit} prompts left
        </span>
        {conn !== "live" && (
          <span className={clsx("flex items-center gap-1 text-xs", conn === "offline" ? "text-red-300" : "text-amber-300")} aria-live="polite">
          {conn === "offline" ? <WifiOff className="h-3.5 w-3.5" aria-hidden /> : <Wifi className="h-3.5 w-3.5" aria-hidden />}{{ connecting: "Connecting…", polling: "Reconnected (polling)", offline: "Reconnecting…" }[conn]}
        </span>
        )}
        <Button size="sm" variant="primary" disabled={!active} reason="The session is not active" onClick={() => setSubmitOpen(true)}>Finish Assessment…</Button>
      </header>

      {(notice || conflict || needFullscreen || s.status !== "ACTIVE") && (
        <div className="space-y-2 border-b border-slate-700 bg-slate-900 px-3 py-2">
          {s.status === "TRANSITIONING" && <Alert tone="ok" title="BUILD submitted — every official test passed">Your BUILD code, marks, prompts and verification note are now frozen. The platform is preparing the DEBUG stage (a small defect is being introduced and validated). The clock is paused while this happens.</Alert>}
          {s.status === "INTERRUPTED" && <Alert tone="warn" title="Session paused by the platform">{s.interruption_note}</Alert>}
          {needFullscreen && active && <Alert tone="warn" title="Full-screen mode is required"><Button size="sm" className="mt-1" onClick={() => document.documentElement.requestFullscreen().catch(() => {})}>Return to full screen</Button></Alert>}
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

      <div className="border-b border-slate-700 lg:hidden"><Tabs dark label="Workspace panels" value={pane} onChange={setPane} tabs={[{ id: "task", label: "Task" }, { id: "code", label: "Code & tests" }, { id: "ai", label: "Assistant" }]} /></div>

      <div className="flex min-h-0 flex-1">
        {/* ---------- left: task ---------- */}
        {!focus && (
          <aside className={clsx("min-w-0 shrink-0 flex-col overflow-auto bg-slate-50 text-slate-900 lg:flex", pane === "task" ? "flex w-full" : "hidden")} style={{ width: undefined, flexBasis: undefined }} aria-label="Task">
            <div className="lg:hidden" />
            <div className="space-y-4 p-4" style={{ width: "100%" }}>
              {s.stage === "DEBUG" && s.debug && (
                <Alert tone="warn" title={`Debug round — ${s.debug.variant_label}`}>
                  {s.debug.note} {s.debug.public_failing_test ? <>Public test <b>{s.debug.public_failing_test}</b> currently fails.</> : <>A hidden test currently fails: use the problem's rules to work out which case is wrong.</>}
                </Alert>
              )}
              <Markdown text={s.challenge.statement_md} />
              <div>
                <h2 className="mb-1 text-sm font-semibold">Public tests ({s.stage})</h2>
                <ul className="space-y-2">
                  {s.challenge.public_tests.map((t: any) => (
                    <li key={t.key} className="rounded border border-slate-200 bg-white p-2 text-xs">
                      <div className="font-semibold">{t.key} · {t.name}</div>
                      <details className="mt-1"><summary className="cursor-pointer text-slate-600">Input and expected output</summary>
                        <pre className="mt-1 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] text-slate-700">in:  {JSON.stringify(t.input)}{"\n"}out: {JSON.stringify(t.expected)}</pre></details>
                    </li>
                  ))}
                </ul>
              </div>
              <p className="text-xs text-slate-500">Score: Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug Test Cases 20. The number of prompts you use is reported separately and does not change the score.</p>
            </div>
          </aside>
        )}
        {!focus && <div role="separator" aria-orientation="vertical" aria-label="Resize task panel" onMouseDown={drag("left")} className="hidden w-1 cursor-col-resize bg-slate-700 hover:bg-teal-500 lg:block" />}
        <style>{`@media (min-width:1024px){aside[aria-label="Task"]{width:${widths.left}px!important}aside[aria-label="Assistant"]{width:${widths.right}px!important}}`}</style>

        {/* ---------- centre: editor + results ---------- */}
        <section className={clsx("min-w-0 flex-1 flex-col lg:flex", pane === "code" ? "flex" : "hidden")} aria-label="Code and tests">
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-700 bg-slate-800 px-2 py-1.5 text-xs">
            <span className="rounded bg-slate-700 px-1.5 py-0.5 text-slate-200">{s.runtime_label || "Python"}</span>
            <span className="text-slate-400">{ORIGIN_LABEL[s.code_origin] && !dirtyRef.current ? ORIGIN_LABEL[s.code_origin] : "Edited"}</span>
            <Badge tone={build ? "blue" : "violet"}>{build ? "Read-only — change code through the assistant" : "Manual editing — assistant off"}</Badge>
            <div className="ml-auto flex flex-wrap items-center gap-1.5">
              <button className="flex items-center gap-1 rounded px-1.5 py-1 text-slate-300 hover:bg-slate-700" onClick={() => setTheme((t) => (t === "vs-dark" ? "light" : "vs-dark"))} title="Switch editor theme">{theme === "vs-dark" ? <Sun className="h-3.5 w-3.5" aria-hidden /> : <Moon className="h-3.5 w-3.5" aria-hidden />}Theme</button>
              <Button size="sm" disabled={!active || !!running} busy={running === "PUBLIC"} reason={!active ? "Session is not active" : "A run is in progress"} onClick={() => runTests("PUBLIC")}><Play className="h-3.5 w-3.5" aria-hidden />Run Tests</Button>
              {build && <Button size="sm" variant="primary" disabled={!active || !!running} busy={running === "CHECK"} reason={!active ? "Session is not active" : "A run is in progress"} onClick={() => setBuildOpen(true)}><ShieldCheck className="h-3.5 w-3.5" aria-hidden />Submit BUILD</Button>}
            </div>
          </div>
          <div className="flex min-h-0 flex-[3]">
            <nav aria-label="Explorer" className="hidden">
              <div className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">Explorer</div>
              {TREE.map((n) => n.folder ? (
                <div key={n.folder}>
                  <button className="flex w-full items-center gap-1 px-2 py-0.5 text-slate-300 hover:bg-slate-800" aria-expanded={!!folders[n.folder]} onClick={() => setFolders((f) => ({ ...f, [n.folder!]: !f[n.folder!] }))}>
                    {folders[n.folder] ? <ChevronDown className="h-3.5 w-3.5" aria-hidden /> : <ChevronRight className="h-3.5 w-3.5" aria-hidden />}<Folder className="h-3.5 w-3.5 text-sky-400" aria-hidden />{n.folder}</button>
                  {folders[n.folder] && n.files!.map((f) => <FileRow key={f} path={f} depth active={file === f} onOpen={openFile} label={f === "src/solution.py" ? mainName : undefined} />)}
                </div>) : <FileRow key={n.file} path={n.file!} active={file === n.file} onOpen={openFile} />)}
            </nav>
            <div className="flex min-w-0 flex-1 flex-col">
              <div role="tablist" aria-label="Open files" className="flex overflow-x-auto border-b border-slate-700 bg-slate-900 text-[13px] [&>*:not(:first-child)]:hidden">
                {openFiles.map((f) => (
                  <div key={f} role="tab" aria-selected={file === f} className={clsx("flex shrink-0 items-center gap-1.5 border-r border-slate-700 px-3 py-1.5", file === f ? "border-t-2 border-t-teal-400 bg-slate-800 text-white" : "text-slate-400 hover:text-slate-200")}>
                    <button onClick={() => setFile(f)}>{f === "src/solution.py" ? mainName : f.split("/").pop()}{f === "src/solution.py" && saveState !== "saved" ? " ●" : ""}</button>
                    {f !== "src/solution.py" && <button aria-label={`Close ${f}`} onClick={() => { setOpenFiles((o) => o.filter((x) => x !== f)); if (file === f) setFile("src/solution.py"); }}><X className="h-3 w-3" /></button>}
                  </div>))}
                {file !== "src/solution.py" && <span className="ml-auto self-center px-3 text-[11px] text-slate-500">read-only</span>}
              </div>
              <div className="min-h-0 flex-1">{file === "src/solution.py" ? <CodeEditor value={code} onChange={onEdit} readOnly={!active || build} fontSize={fontSize}
            onLargePaste={(chars, lines) => report("large_paste", { chars, lines, target: "editor" })} language={lang.monaco} path={`src/${mainName}`} theme={theme} /> : <CodeEditor key={file} value={virtual[file] ?? ""} onChange={() => {}} readOnly fontSize={fontSize} language={file.endsWith(".json") ? "json" : "markdown"} path={file} theme={theme} />}</div></div></div>
          <div className="flex min-h-0 flex-[2] flex-col border-t border-slate-700 bg-slate-900">
            <Tabs dark label="Results" value={tab} onChange={setTab} tabs={[{ id: "public", label: "Test results" }, { id: "check", label: "BUILD submission" }, { id: "output", label: "Terminal output" }, { id: "history", label: "Revision history" }]} />
            <div role="tabpanel" className="min-h-0 flex-1 overflow-auto p-3 text-sm">
              {running && <div className="mb-2 flex items-center gap-2 text-slate-300"><Loader2 className="h-4 w-4 animate-spin" aria-hidden />Running in the isolated sandbox…</div>}
              {tab === "public" && (!lastPublic ? <p className="text-slate-400">No run yet in this stage. Run the public tests to see detailed feedback.</p> : lastPublic.infra_error ? <Alert tone="warn">{lastPublic.infra_error}</Alert> : (
                <ul className="space-y-2">
                  <li className="text-xs text-slate-400">Code {lastPublic.code_sha} · {when(lastPublic.created_at)}</li>
                  {lastPublic.public.map((t: any) => (
                    <li key={t.key} className="rounded border border-slate-700 bg-slate-800 p-2">
                      <div className="flex flex-wrap items-center gap-2"><Badge tone={OUTCOME_TONE[t.outcome]}>{t.outcome === "PASS" ? "✓ pass" : `✗ ${t.outcome.replace(/_/g, " ").toLowerCase()}`}</Badge><span className="font-medium">{t.key}</span><span className="text-slate-400">{t.name}</span><span className="ml-auto text-xs text-slate-500">{t.duration_ms} ms</span></div>
                      {t.outcome !== "PASS" && (
                        <pre className="mt-2 overflow-auto whitespace-pre-wrap break-all font-mono text-xs text-slate-300">expected: {JSON.stringify(t.expected)}{"\n"}actual:   {t.actual === null ? "(no valid result)" : JSON.stringify(t.actual)}{t.stderr ? `\n${t.stderr.trim().split("\n").slice(-3).join("\n")}` : ""}</pre>
                      )}
                    </li>
                  ))}
                </ul>
              ))}
              {tab === "check" && (!lastCheck ? <p className="text-slate-400">{build ? "“Submit BUILD” runs every official BUILD test. If any fail you keep working; if all pass, your BUILD is frozen and the DEBUG stage opens automatically." : "Your BUILD submission passed. Use Run Tests while you repair the code, then Finish Assessment."}</p> : lastCheck.infra_error ? <Alert tone="warn">{lastCheck.infra_error}</Alert> : (
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2"><Badge tone={lastCheck.all_passed ? "teal" : "amber"}>{lastCheck.all_passed ? "✓ all official tests pass" : "✗ not all tests pass — keep working and submit BUILD again"}</Badge><span className="text-xs text-slate-400">code {lastCheck.code_sha} · {when(lastCheck.created_at)}</span></div>
                  <p>Public: {lastCheck.public.filter((t: any) => t.outcome === "PASS").length} of {lastCheck.public.length} pass. Hidden: <b>{lastCheck.hidden_aggregate.passed} of {lastCheck.hidden_aggregate.total}</b> pass.</p>
                  <p className="text-xs text-slate-400">Hidden test inputs, outputs and errors are never shown. Use the statement’s rules to reason about what is missing.</p>
                </div>
              ))}
              {tab === "output" && (!lastPublic || lastPublic.infra_error ? <p className="text-slate-400">Program output of public tests appears here.</p> : (
                <div className="space-y-2">{lastPublic.public.map((t: any) => (
                  <div key={t.key}><div className="text-xs font-semibold text-slate-300">{t.key}</div><pre className="overflow-auto whitespace-pre-wrap break-all rounded bg-slate-950 p-2 font-mono text-xs text-slate-300">{(t.stdout || "").trim() || "(no stdout)"}{t.stderr ? `\n--- stderr ---\n${t.stderr.trim()}` : ""}</pre></div>
                ))}</div>
              ))}
              {tab === "history" && (
                <ol className="space-y-1.5">
                  {[...(nq.data || [])].reverse().map((sn) => (
                    <li key={sn.id} className="flex flex-wrap items-center gap-2 rounded border border-slate-700 bg-slate-800 px-2 py-1.5 text-xs">
                      <span className="font-mono text-slate-200">rev {sn.revision}</span><Badge tone={sn.origin === "GENERATED" ? "blue" : sn.origin === "MUTATED" || sn.origin === "PREPARED_VARIANT" ? "violet" : "slate"}>{ORIGIN_LABEL[sn.origin]}</Badge>
                      <span className="text-slate-400">{sn.stage} · {when(sn.created_at)} · {sn.sha}</span>
                    </li>
                  ))}
                  <li className="pt-1 text-xs text-slate-500">History is a record for you and the evaluators. Earlier versions cannot be restored.</li>
                </ol>
              )}
            </div>
          </div>
        </section>

        {!focus && <div role="separator" aria-orientation="vertical" aria-label="Resize assistant panel" onMouseDown={drag("right")} className="hidden w-1 cursor-col-resize bg-slate-700 hover:bg-teal-500 lg:block" />}
        {/* ---------- right: assistant ---------- */}
        {!focus && (
          <aside className={clsx("min-w-0 shrink-0 flex-col bg-slate-800 lg:flex", pane === "ai" ? "flex w-full" : "hidden")} aria-label="Assistant">
            {proctor?.enabled && proctor.webcam && <div className="flex items-center gap-2 border-b border-slate-700 px-3 py-2 text-[11px] text-slate-400"><video ref={camRef} muted playsInline className="h-12 w-16 rounded bg-black object-cover" aria-label="Your camera preview" />
              <span><span className="inline-flex items-center gap-1 font-medium text-slate-200"><span className="h-2 w-2 rounded-full bg-red-500" aria-hidden />Proctored</span><br /><span aria-live="polite">{monitorStatus}</span></span></div>}
            <div className="border-b border-slate-700 p-3 text-xs">
              <div className="flex items-baseline justify-between"><span className="text-base font-semibold text-slate-100">{pr.remaining} <span className="text-sm font-normal text-slate-400">prompts left</span></span><span className="text-slate-400">{pr.used} used{pr.pending ? ` · ${pr.pending} in progress` : ""} of {pr.limit}</span></div>
              <div data-testid="prompt-meter" className="mt-1.5 h-2 w-full overflow-hidden rounded bg-slate-600" role="img" aria-label={`${pr.remaining} of ${pr.limit} prompts left`}><div className={pr.remaining <= Math.ceil(pr.limit * 0.1) ? "h-full bg-red-400" : pr.remaining <= Math.ceil(pr.limit * 0.2) ? "h-full bg-amber-400" : "h-full bg-teal-500"} style={{ width: `${Math.min(100, (100 * (pr.used + pr.pending)) / Math.max(1, pr.limit))}%` }} /></div>
              {build && !noPrompts && pr.remaining <= Math.ceil(pr.limit * 0.2) && <div role="status" className="mt-1.5 text-amber-200">Only {pr.remaining} prompt{pr.remaining === 1 ? "" : "s"} left. Make each request specific: name the failing test and the change you want.</div>}
              <button className="mt-2 text-[11px] text-slate-300 underline" aria-expanded={showIntel} onClick={() => setShowIntel((v) => !v)}>{showIntel ? "Hide" : "Show"} token usage and tips</button>
              {showIntel && <>{s.token_intel && (() => {
                const ti = s.token_intel; const tgt = ti.advisory_target; const pct = tgt ? Math.min(100, (100 * ti.processed_tokens) / tgt) : 0;
                return (
                  <div className="mt-3" data-testid="token-meter">
                    <div className="flex items-baseline justify-between"><span className="text-slate-200"><b className="tabular-nums text-slate-100">{ti.processed_tokens.toLocaleString()}</b> tokens used</span>
                      <span className="text-slate-400">{tgt ? `${Math.max(0, tgt - ti.processed_tokens).toLocaleString()} left of ${tgt.toLocaleString()} (advisory)` : "no token target"}</span></div>
                    {tgt ? <div className="mt-1.5 h-2 w-full overflow-hidden rounded bg-slate-600" role="img" aria-label={`${Math.round(pct)}% of the advisory token target used`}><div className={pct >= 90 ? "h-full bg-red-400" : pct >= 70 ? "h-full bg-amber-400" : "h-full bg-sky-400"} style={{ width: `${pct}%` }} /></div> : null}
                    {tgt && pct >= 70 && <div role="status" className="mt-1.5 text-amber-200">High token use. Ask for a focused change and refer to the failing test instead of repeating the problem.</div>}
                  </div>);
              })()}
              {s.token_intel && <TokenIntel ti={s.token_intel} />}</>}
              {!build && <div role="note" className="mt-2 rounded border border-violet-400 bg-violet-950 p-2 text-violet-100">The assistant is switched off in the DEBUG stage. Read the failing test, edit the code yourself, run the tests and submit.</div>}
              {build && noPrompts && <div role="alert" className="mt-2 rounded border border-amber-400 bg-amber-950 p-2 text-amber-100">All {pr.limit} prompts are used. You can still apply a completed suggestion, run tests and submit.</div>}
            </div>
            <div className="min-h-0 flex-1 space-y-3 overflow-auto p-3 text-sm" aria-live="polite">
              {s.mode === "REPLAY" && <Alert tone="warn">Scripted replay assistant — not a live model. It reacts only to what your requests ask for.</Alert>}
              {!mq.data?.length && !stream && <p className="text-slate-400">Describe what you need. The task statement, your current code and the latest public test feedback are attached automatically — you do not need to paste them.</p>}
              {(mq.data || []).map((m) => m.role === "candidate" ? (
                <div key={m.id} className="ml-6 rounded-lg bg-teal-900/60 p-2.5">
                  <div className="mb-1 flex items-center gap-2 text-[11px] text-teal-200">You · {m.stage}{m.kind === "DRAFT" && <Badge tone="amber">Verification note — not sent</Badge>}</div>
                  <div className="whitespace-pre-wrap break-words">{m.text}</div>
                </div>
              ) : (
                <div key={m.id} className="mr-6 rounded-lg bg-slate-700 p-2.5">
                  <div className="mb-1 text-[11px] text-slate-300">Assistant{m.evidence?.late ? " · arrived after time expired" : ""}</div>
                  <div className="whitespace-pre-wrap break-words">{m.text.replace(/```[\s\S]*?```/g, m.code_artifact ? "[proposed code — review below]" : "$&")}</div>
                  {m.evidence?.patch_error && <div className="mt-2 rounded border border-amber-500 bg-amber-950 p-1.5 text-xs text-amber-100">The assistant returned a patch that could not be applied safely ({m.evidence.patch_error}). Nothing was changed. You can ask again.</div>}
                  {m.code_artifact && discarded.includes(m.id) && !m.applied_revision && <div className="mt-2 text-xs text-slate-400">Discarded. <button className="underline" onClick={() => setDiscarded((x) => x.filter((i) => i !== m.id))}>Undo</button></div>}
                  {m.code_artifact && !(discarded.includes(m.id) && !m.applied_revision) && (m.applied_revision
                    ? <div className="mt-2 text-xs text-teal-300">✓ Applied as revision {m.applied_revision}</div>
                    : <Button size="sm" className="mt-2" disabled={!active || !build} reason={!build ? "Suggestions cannot be applied in the DEBUG stage" : "Session is not active"} onClick={() => setDiffMsg(m)}>Review diff &amp; apply</Button>)}
                  {m.code_artifact && !m.applied_revision && !discarded.includes(m.id) && <button className="ml-2 mt-2 text-xs text-slate-300 underline" onClick={() => setDiscarded((x) => [...x, m.id])}>Discard</button>}
                  {m.evidence?.response_mode === "PATCH" && m.code_artifact && <span className="ml-2 text-[11px] text-slate-400">focused patch</span>}
                </div>
              ))}
              {(stream || s.active_request_id) && (
                <div className="mr-6 rounded-lg bg-slate-700 p-2.5"><div className="mb-1 flex items-center gap-1.5 text-[11px] text-slate-300"><Loader2 className="h-3 w-3 animate-spin" aria-hidden />Assistant is answering…</div>
                  <div className="whitespace-pre-wrap break-words font-mono text-xs">{stream?.text}</div></div>
              )}
              <div ref={chatEnd} />
            </div>
            <div className="border-t border-slate-700 p-3">
              {preview?.hints?.length > 0 && (
                <ul className="mb-2 space-y-1">{preview.hints.map((h: any) => (
                  <li key={h.id} className={clsx("flex gap-1.5 rounded border p-1.5 text-xs", h.severity === "warn" ? "border-amber-500 bg-amber-950 text-amber-100" : "border-sky-600 bg-sky-950 text-sky-100")}><Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />{h.text}</li>
                ))}</ul>
              )}
              <label className="sr-only" htmlFor="prompt">Request to the assistant</label>
              <textarea id="prompt" rows={4} value={prompt} onChange={(e) => setPrompt(e.target.value)} disabled={!active || !build} maxLength={8000}
                onPaste={blocked("paste_blocked")} onDrop={blocked("drop_blocked")} onDragOver={(e) => e.preventDefault()}
                onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && prompt.trim() && !sending && !s.active_request_id && !noPrompts) send(); }}
                placeholder={!active ? "The session is read-only." : !build ? "The assistant is off in the DEBUG stage." : "The assistant cannot see the problem: describe the rules, inputs and expected output yourself… (paste is switched off)"}
                className="w-full resize-none rounded-md border border-slate-600 bg-slate-900 p-2 text-sm text-slate-100 placeholder:text-slate-500" />
              {preview && !preview.error && preview.input_estimate !== undefined && (
                <div className="mt-1 text-xs text-slate-400">
                  <div>Sending uses 1 prompt ({pr.remaining} remaining), whatever its length.{" "}
                    <button className="underline" onClick={() => setShowCtx((v) => !v)} aria-expanded={showCtx}>{showCtx ? "Hide" : "Show"} context</button></div>
                  {showCtx && (
                    <div className="mt-2 rounded border border-slate-600 bg-slate-900 p-2">
                      <div className="font-semibold text-slate-200">Sent with this request</div>
                      <ul className="ml-4 list-disc">{preview.included.map((x: string) => <li key={x}>{x}</li>)}</ul>
                      {preview.omitted.length > 0 && <><div className="mt-1 font-semibold text-slate-200">Left out</div><ul className="ml-4 list-disc">{preview.omitted.map((x: string) => <li key={x}>{x}</li>)}</ul></>}
                      <div className="mt-2 font-semibold text-slate-200">Context reduction</div>
                      <div>The platform sends a reduced context that is about {preview.comparison.estimated_reduction_percent}% smaller than the full conversation. This does not change your prompt count.</div>
                      <div className="text-slate-500">{preview.comparison.label} Counted with: {preview.counting_method}.</div>
                    </div>
                  )}
                </div>
              )}
              {preview?.error && <div className="mt-1 text-xs text-amber-300">{preview.error}</div>}
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Button variant="primary" size="sm" busy={sending} onClick={send}
                  disabled={!active || !build || !prompt.trim() || !!s.active_request_id || noPrompts}
                  reason={!active ? "Session is not active" : !build ? "The assistant is off in the DEBUG stage" : s.active_request_id ? "The assistant is still answering" : noPrompts ? "All prompts are used" : "Type a request first"}>
                  <Send className="h-3.5 w-3.5" aria-hidden />Send</Button>
                <Button size="sm" variant="ghost" className="!text-slate-300 hover:!bg-slate-700" disabled={!active || !build || s.build_passed || !prompt.trim() || prompt.length > 4000} reason={!build || s.build_passed ? "The note is frozen once BUILD has passed" : prompt.length > 4000 ? "The note can be at most 4,000 characters" : "Type the note first"} onClick={saveDraft} title="Optional: record what you would verify or change next. Not sent to the assistant; uses no prompt.">Save verification note (not sent)</Button>
                <span className="ml-auto text-[11px] text-slate-500">Ctrl/⌘+Enter to send</span>
              </div>
            </div>
          </aside>
        )}
      </div>

      <Dialog open={!!diffMsg} onClose={() => setDiffMsg(null)} title="Review proposed code" wide>
        {diffMsg && (<>
          <p className="mb-2 text-sm text-slate-600">Changes from your current code (revision {revRef.current}) to the assistant’s proposal. Nothing changes until you apply it.</p>
          <DiffView before={code} after={diffMsg.code_artifact} />
          <div className="mt-4 flex justify-end gap-2"><Button onClick={() => setDiffMsg(null)}>Cancel</Button><Button onClick={() => { setDiscarded((x) => [...x, diffMsg.id]); setDiffMsg(null); }}>Discard</Button><Button variant="primary" onClick={applyProposal}>Apply as new revision</Button></div>
        </>)}
      </Dialog>

      <Dialog open={buildOpen} onClose={() => setBuildOpen(false)} title="Submit BUILD?">
        <div className="space-y-3 text-sm text-slate-700">
          <p>This runs every official BUILD test on your current code (revision {revRef.current}).</p>
          <ul className="ml-5 list-disc space-y-1"><li>If any test fails, nothing is frozen and you keep working.</li><li>If all pass, your code, BUILD marks, prompts and verification note are frozen, and the DEBUG stage starts automatically: the assistant is switched off and you repair a defect by hand.</li></ul>
          {!mq.data?.some((x: any) => x.kind === "DRAFT") && <p className="rounded bg-slate-50 p-2 text-xs text-slate-600">Optional: you have not saved a verification note. It cannot be added after BUILD passes.</p>}
          <div className="flex justify-end gap-2 pt-1"><Button onClick={() => setBuildOpen(false)}>Keep working</Button><Button variant="primary" onClick={() => { setBuildOpen(false); runTests("CHECK"); }}>Submit BUILD</Button></div>
        </div>
      </Dialog>

      <Dialog open={submitOpen} onClose={() => setSubmitOpen(false)} title="Finish the assessment?">
        <div className="space-y-3 text-sm text-slate-700">
          <Alert tone="warn">This is final. Your current saved code (revision {revRef.current}) will be evaluated and the workspace becomes read-only.{s.stage === "BUILD" && " Your BUILD has not passed yet, so the DEBUG stage will be marked as not reached. Use Submit BUILD first if you want to continue."}</Alert>
          {s.stage === "DEBUG" && (<>
            <p className="text-xs text-slate-500">Optional reflection. It is shown to evaluators and is <b>not scored</b>.</p>
            <Field label="What failed?"><input className={inputCls} value={reflection.what_failed} onChange={(e) => setReflection({ ...reflection, what_failed: e.target.value })} maxLength={1000} /></Field>
            <Field label="Which condition did you change?"><input className={inputCls} value={reflection.what_changed} onChange={(e) => setReflection({ ...reflection, what_changed: e.target.value })} maxLength={1000} /></Field>
            <Field label="Which regression check protects the fix?"><input className={inputCls} value={reflection.regression_check} onChange={(e) => setReflection({ ...reflection, regression_check: e.target.value })} maxLength={1000} /></Field>
          </>)}
          <div className="flex justify-end gap-2 pt-1"><Button onClick={() => setSubmitOpen(false)}>Keep working</Button><Button variant="danger" onClick={submit}>Finish and submit</Button></div>
        </div>
      </Dialog>
    </div>
  );
}
