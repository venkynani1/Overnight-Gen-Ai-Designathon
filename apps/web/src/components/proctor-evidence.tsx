"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, when } from "@/lib/api";
import { Alert, Badge, Dialog, Spinner } from "./ui";

const LABEL: Record<string, string> = { phone_detected: "Mobile phone", multiple_faces: "Another person", face_missing: "No face", looking_away: "Looking away",
  voice_detected: "Sustained talking", camera_off: "Camera off", mic_off: "Microphone off", tab_hidden: "Left the tab", fullscreen_exit: "Left full screen",
  large_paste: "Large paste", device_detected: "Other device" };

/** Staff view of the camera evidence: identity selfie, flagged moments with their photo, and the periodic photos. */
export function ProctorEvidence({ sid }: { sid: string }) {
  const q = useQuery({ queryKey: ["proctor", sid], queryFn: () => api(`/review/sessions/${sid}/proctor`) });
  const [open, setOpen] = useState<any>(null);
  if (q.isLoading) return <Spinner />;
  if (q.error) return <Alert tone="error">{(q.error as Error).message}</Alert>;
  const d = q.data;
  if (!d.proctoring?.enabled) return <p className="text-sm text-slate-500">This assessment was not proctored.</p>;
  const flagged = d.snapshots.filter((s: any) => s.kind === "event");
  const periodic = d.snapshots.filter((s: any) => s.kind === "periodic");
  const counted = new Set(d.counted_types);
  return (
    <div className="space-y-4 text-sm">
      <div className="flex flex-wrap gap-4">
        {d.identity.photo && <figure><img src={d.identity.photo} alt="Identity selfie" className="h-32 rounded-lg border" /><figcaption className="mt-1 text-xs text-slate-400">Identity selfie · {d.identity.name || "no name typed"}</figcaption></figure>}
        <div>
          <div className="mb-1 font-semibold">Signals ({d.violations} counted towards the warning limit of {d.proctoring.max_warnings ?? 3})</div>
          <div className="flex flex-wrap gap-1.5">{Object.entries(d.counts).filter(([k]) => LABEL[k]).map(([k, n]: any) => <Badge key={k} tone={counted.has(k) ? "red" : "amber"}>{LABEL[k]} × {n}</Badge>)}
            {!Object.keys(d.counts).some((k) => LABEL[k]) && <span className="text-slate-500">No monitoring signals.</span>}</div>
          <p className="mt-1 text-xs text-slate-500">Red signals count as warnings; amber ones are noted for review only. Signals are evidence for a human decision and never change the score.</p>
        </div>
      </div>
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
