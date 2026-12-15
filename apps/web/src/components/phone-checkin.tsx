"use client";
/* Laptop side of the phone check-in: a QR code to scan, then live progress of the ID photo and room scan. */
import { CheckCircle2, Circle, QrCode, RefreshCw, Smartphone, XCircle } from "lucide-react";
import QRCode from "qrcode";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Alert, Button } from "./ui";

type Checkin = { status: string; need: { id: boolean; room: boolean }; id_done: boolean; room_done: boolean; complete: boolean;
  photos: Record<string, { label: string; ok: boolean; problem?: string }>; id_summary?: { id_type: string; name_on_id: string; last4: string } };
const ROOMS: [string, string][] = [["room_front", "In front of you"], ["room_left", "Your left"], ["room_right", "Your right"], ["room_behind", "Behind you"], ["desk", "Your desk"]];

export function PhoneCheckin({ sid, roomRequired, onChange }: { sid: string; roomRequired: boolean; onChange: (c: Checkin | null) => void }) {
  const [qr, setQr] = useState<string | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [c, setC] = useState<Checkin | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api<{ checkin: Checkin | null }>(`/sessions/${sid}/checkin`).then((r) => { setC(r.checkin); onChange(r.checkin); }).catch(() => {}); }, [sid]); // eslint-disable-line
  useEffect(() => {   // follow the phone every 3 s while a QR is shown and the check-in is not complete
    if (!url || c?.complete) return;
    const t = setInterval(async () => {
      try { const r = await api<{ checkin: Checkin | null }>(`/sessions/${sid}/checkin`); setC(r.checkin); onChange(r.checkin); } catch { /* next poll */ }
    }, 3000);
    return () => clearInterval(t);
  }, [url, c?.complete, sid]); // eslint-disable-line
  const show = async () => {
    setBusy(true); setErr(null);
    try {
      const r = await api<{ url: string; checkin: Checkin }>(`/sessions/${sid}/checkin`, { body: {} });
      setUrl(r.url); setC(r.checkin); onChange(r.checkin);
      setQr(await QRCode.toDataURL(r.url, { width: 220, margin: 1, errorCorrectionLevel: "M" }));
    } catch (e) { setErr((e as ApiError).message); } finally { setBusy(false); }
  };
  const done = !!c?.complete;
  return (
    <div className="rounded-lg border border-violet-400/30 bg-violet-500/10 p-3 text-slate-200">
      <div className="flex items-center gap-2 font-semibold text-slate-50"><Smartphone className="h-4 w-4 text-violet-300" aria-hidden />Phone check-in{roomRequired ? " (required)" : " (recommended for the ID)"}</div>
      <p className="mt-1 text-sm">{roomRequired
        ? "Use your phone to photograph your ID and your room: in front, left, right, behind you, and your desk. No app is needed. Nobody else may be in the room and no other phone or device may be within reach."
        : "Your phone's camera reads an ID card much more clearly than a laptop webcam. Scan the code to photograph your ID with your phone, or use the laptop camera below."}</p>
      {done ? (
        <p className="mt-2 flex items-center gap-2 text-sm font-medium text-teal-200"><CheckCircle2 className="h-4 w-4" aria-hidden />Check-in complete. Put your phone away, out of reach.</p>
      ) : !qr ? (
        <Button size="sm" variant="primary" className="mt-2" busy={busy} onClick={show}><QrCode className="h-4 w-4" aria-hidden />Show the QR code</Button>
      ) : (
        <div className="mt-3 flex flex-wrap items-start gap-4">
          <img src={qr} alt="QR code to open the check-in on your phone" className="h-[180px] w-[180px] rounded-lg bg-white p-1.5" />
          <div className="min-w-[14rem] flex-1 text-sm">
            <p>Open your phone's camera and point it at the code, then follow the steps on the phone. The code works for 20 minutes.</p>
            <p className="mt-1 text-xs text-slate-400">No camera app that reads codes? Type this address on your phone: <span className="break-all font-mono text-slate-300">{url}</span></p>
            <p className="mt-2 text-xs">{c?.status === "WAITING" ? "Waiting for your phone…" : c?.status === "OPENED" ? "Your phone is connected." : ""}</p>
            <Button size="sm" variant="ghost" className="mt-1" onClick={show}><RefreshCw className="h-3.5 w-3.5" aria-hidden />Show a new QR code</Button>
          </div>
        </div>
      )}
      {c && (c.need.id || c.need.room) && (
        <ul className="mt-3 grid gap-1 text-xs sm:grid-cols-2">
          {c.need.id && <li className="flex items-center gap-1.5">{c.id_done ? <CheckCircle2 className="h-3.5 w-3.5 text-teal-300" /> : <Circle className="h-3.5 w-3.5 text-slate-500" />}ID{c.id_summary ? `: ${c.id_summary.id_type}${c.id_summary.name_on_id ? `, ${c.id_summary.name_on_id}` : ""}` : ""}</li>}
          {c.need.room && ROOMS.map(([k, label]) => { const p = c.photos?.[k]; return (
            <li key={k} className="flex items-center gap-1.5">{p ? (p.ok ? <CheckCircle2 className="h-3.5 w-3.5 text-teal-300" /> : <XCircle className="h-3.5 w-3.5 text-red-300" />) : <Circle className="h-3.5 w-3.5 text-slate-500" />}
              {label}{p && !p.ok ? ": retake needed" : ""}</li>); })}
        </ul>
      )}
      {err && <Alert tone="error" className="mt-2">{err}</Alert>}
    </div>
  );
}
