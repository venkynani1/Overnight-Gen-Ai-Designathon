"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, when } from "@/lib/api";
import { Alert, Badge, Dialog, Spinner } from "./ui";

const LABEL: Record<string, string> = { id_qr_invalid: "Aadhaar QR signature invalid", id_qr_mismatch: "Aadhaar QR differs from card", id_name_mismatch: "Name on ID differs", id_face_mismatch: "ID photo differs from selfie", id_check_missing: "ID check missing", identity_mismatch: "Face did not match", identity_unverified: "Face not re-checked", liveness_failed: "Liveness check incomplete", phone_detected: "Mobile phone", multiple_faces: "Another person", face_missing: "No face", looking_down: "Looking down (long)", eyes_off_screen: "Eyes off the screen", head_turning: "Head turning away repeatedly", lip_movement: "Mouth moving (talking)", looking_away: "Looking away",
  voice_detected: "Sustained talking", background_noise: "Loud background noise", evidence_clip: "Video clip saved", room_scan_issue: "Room scan: retake needed", room_scan_done: "Room scan completed", phone_checkin_done: "Phone check-in completed", checkin_room_front: "Room scan: in front", checkin_room_left: "Room scan: left", checkin_room_right: "Room scan: right", checkin_room_behind: "Room scan: behind", checkin_desk: "Room scan: desk", monitoring_degraded: "Camera checks not running", camera_off: "Camera off", mic_off: "Microphone off", tab_hidden: "Left the tab", fullscreen_exit: "Left full screen",
  large_paste: "Large paste", device_detected: "Other device", second_screen: "Second display", multiple_tabs: "Second tab",
  virtual_camera: "Virtual camera", devtools_suspected: "Developer tools", monitoring_silent: "Monitoring went silent",
  prompt_not_typed: "Prompt not typed", large_edit: "Large code change", focus_lost: "Window lost focus", snapshot_restore: "Restored earlier code" };
const SEV_TONE: Record<string, "red" | "amber" | "slate"> = { high: "red", medium: "amber", low: "slate" };

/** Staff view of the camera evidence: identity selfie, flagged moments with their photo, and the periodic photos. */
export function ProctorEvidence({ sid }: { sid: string }) {
  const q = useQuery({ queryKey: ["proctor", sid], queryFn: () => api(`/review/sessions/${sid}/proctor`) });
  const [open, setOpen] = useState<any>(null);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <Alert tone="error">{(q.error as Error).message}</Alert>;
  const d = q.data;
  if (!d.proctoring?.enabled) return <p className="text-sm text-slate-500">This assessment was not proctored.</p>;
  const flagged = d.snapshots.filter((s: any) => s.kind === "event");
  const clips = d.snapshots.filter((s: any) => s.kind === "clip");
  const periodic = d.snapshots.filter((s: any) => s.kind === "periodic");
  const counted = new Set(d.counted_types);
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap gap-4">
        {d.identity.photo && <figure><img src={d.identity.photo} alt="Identity selfie" className="h-32 rounded-lg border" /><figcaption className="mt-1 text-xs text-slate-400">Identity selfie · {d.identity.name || "no name typed"}
          {d.proctoring?.identity && <span className="block">{d.identity.face_enrolled ? `Face matching on · liveness ${(d.identity.liveness?.passed || []).length}/${(d.identity.liveness?.required || []).length} · last check ${d.identity.last_check ? new Date(d.identity.last_check).toLocaleTimeString() : "—"}` : "Face matching not available for this attempt"}</span>}</figcaption></figure>}
        {d.id_check && <IdEvidence c={d.id_check} />}
        <div>
          {d.severity && <div className="mb-3 flex flex-wrap items-center gap-2"><span className="font-semibold">Risk: {d.severity.risk_level}</span>
            <Badge tone="red">High × {d.severity.high}</Badge><Badge tone="amber">Medium × {d.severity.medium}</Badge><Badge tone="slate">Low × {d.severity.low}</Badge>
            <span className="text-xs text-slate-500">score {d.severity.risk_score}/100, advisory</span></div>}
          <div className="mb-1 font-semibold">Signals ({d.violations} counted towards the warning limit of {d.proctoring.max_warnings ?? 3})</div>
          <div className="flex flex-wrap gap-1.5">{Object.entries(d.counts).filter(([k]) => LABEL[k]).map(([k, n]: any) => {
            const sev = d.events.find((e: any) => e.type === k)?.severity || "low";
            return <Badge key={k} tone={SEV_TONE[sev]}>{LABEL[k]} × {n}{counted.has(k) ? " · counts" : ""}</Badge>; })}
            {!Object.keys(d.counts).some((k) => LABEL[k]) && <span className="text-slate-500">No monitoring signals.</span>}</div>
          <p className="mt-1 text-xs text-slate-500">Red is high severity, amber medium, grey low. Signals marked "counts" count towards the warning limit; the rest are for review only. Signals are evidence for a human decision and never change the score.</p>
        </div>
      </div>
      {clips.length > 0 && <div>
        <h3 className="mb-2 font-semibold">Video clips of flagged moments ({clips.length})</h3>
        <p className="mb-2 text-xs text-slate-500">Each clip covers the seconds before and about 5 seconds after a high-severity signal{clips.some((c: any) => c.meta?.audio) ? ", with sound" : ""}. Nothing else was recorded.</p>
        <div className="grid gap-3 sm:grid-cols-2">{clips.map((c: any) => (
          <figure key={c.id} className="overflow-hidden rounded-lg border border-red-500/30 bg-black">
            {c.image ? <video src={c.image} controls preload="metadata" className="aspect-video w-full" aria-label={`Clip: ${LABEL[c.event_type] || c.event_type}`} /> : <div className="grid aspect-video place-items-center text-xs text-slate-500">Clip deleted</div>}
            <figcaption className="bg-slate-950 p-2 text-xs"><span className="font-semibold text-red-200">{LABEL[c.event_type] || c.event_type}</span> · {when(c.at)} · {c.meta?.seconds ?? "?"} s</figcaption>
          </figure>))}</div>
      </div>}
      <div>
        <h3 className="mb-2 font-semibold">Flagged moments ({flagged.length})</h3>
        {flagged.length === 0 ? <p className="text-slate-500">No photo was flagged.</p> : (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{flagged.map((s: any) => (
            <button key={s.id} type="button" onClick={() => setOpen(s)} className="overflow-hidden rounded-lg border border-red-500/30 bg-red-500/10 text-left">
              <img src={s.image} alt={LABEL[s.event_type] || s.event_type} className="aspect-[4/3] w-full object-cover" />
              <div className="p-2 text-xs"><div className="font-semibold text-red-200">{LABEL[s.event_type] || s.event_type}</div><div className="text-slate-400">{when(s.at)}</div></div></button>))}</div>)}
      </div>
      <div>
        <h3 className="mb-2 font-semibold">Periodic photos ({periodic.length})</h3>
        {periodic.length === 0 ? <p className="text-slate-500">None yet.</p> : (
          <div className="grid grid-cols-4 gap-2 sm:grid-cols-6">{periodic.map((s: any) => (
            <button key={s.id} type="button" onClick={() => setOpen(s)} className="overflow-hidden rounded border"><img src={s.image} alt={`Photo at ${when(s.at)}`} className="aspect-[4/3] w-full object-cover" /></button>))}</div>)}
      </div>
      <Dialog open={!!open} onClose={() => setOpen(null)} title={open ? `${open.kind === "event" ? LABEL[open.event_type] || open.event_type : "Periodic photo"} · ${when(open.at)}` : ""} wide>
        {open && <img src={open.image} alt="" className="w-full rounded" />}
      </Dialog>
    </div>
  );
}


function IdEvidence({ c }: { c: any }) {
  const tone = (r: string) => (r === "match" || r === "valid" ? "teal" : r === "not_checked" || r === "review" ? "slate" : "red");
  const qr = c.qr;
  return (
    <figure className="max-w-xs">
      {c.image ? <img src={c.image} alt={`${c.id_label} with numbers hidden`} className="h-32 rounded-lg border" /> : <div className="flex h-32 w-48 items-center justify-center rounded-lg border text-xs text-slate-500">ID photo deleted</div>}
      <figcaption className="mt-1 space-y-1 text-xs text-slate-400">
        <span className="block">{c.id_label}{c.number_last4 ? ` ending ${c.number_last4}` : ""} · name on card “{c.name_on_id || "not read"}”</span>
        <span className="flex flex-wrap gap-1">
          <Badge tone={tone(c.name_result)}>Name {c.name_result} ({Math.round((c.name_score || 0) * 100)}%)</Badge>
          <Badge tone={tone(c.face_result)}>{c.face_result === "not_checked" ? "Card photo not compared" : `Card photo ${c.face_result} (${c.face_distance})`}</Badge>
          {qr && <Badge tone={qr.read ? tone(qr.signature) : "slate"}>{!qr.read ? "QR not read" : qr.signature === "valid" ? "UIDAI QR signature valid" : qr.signature === "INVALID" ? "QR signature INVALID" : "QR read, signature not checked"}</Badge>}
          {qr?.read && !qr.last4_matches && <Badge tone="red">QR last 4 digits differ</Badge>}
        </span>
        {qr?.note && <span className="block">{qr.note}</span>}
      </figcaption>
    </figure>
  );
}
