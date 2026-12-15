"use client";
/* Phone check-in, opened by scanning the QR code on the laptop. No app and no login: the link is the key, for this
   one attempt, for 20 minutes. Step 1: photograph a government ID (read on this phone; only a masked copy is sent).
   Step 2: a room scan, front, left, right, behind and the desk, each checked for people and phones. */
import { Camera, CheckCircle2, Loader2, RotateCcw, ShieldCheck, Smartphone } from "lucide-react";
import { use, useCallback, useEffect, useRef, useState } from "react";
import { IdCheck, type IdCheckResult } from "@/components/id-check";
import { Alert, Button } from "@/components/ui";
import { countRoom, preloadRoomScan, toCanvas, type RoomCounts } from "@/lib/roomscan";

type Photo = { label: string; ok: boolean; problem?: string };
type State = { assessment: string; candidate: string; names: string[]; rooms: { kind: string; label: string }[];
  checkin: { need: { id: boolean; room: boolean }; id_done: boolean; room_done: boolean; complete: boolean; photos: Record<string, Photo> } };
const HINT: Record<string, string> = {
  room_front: "Stand behind your laptop and photograph the wall in front of you.",
  room_left: "Turn to your left and photograph that side of the room.",
  room_right: "Turn to your right and photograph that side of the room.",
  room_behind: "Turn around and photograph the area behind your chair.",
  desk: "Photograph your whole desk from above: only the laptop for the assessment, nothing else.",
};

async function call(path: string, body?: unknown) {
  const r = await fetch(`/api${path}`, body === undefined ? {} : { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j?.error?.message || "Something went wrong. Try again.");
  return j;
}

export default function PhoneCheckin({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params);
  const [s, setS] = useState<State | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [cam, setCam] = useState<MediaStream | null>(null);
  const [camErr, setCamErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ kind: string; counts: RoomCounts | null; problem?: string | null } | null>(null);
  const video = useRef<HTMLVideoElement>(null);

  const load = useCallback(async () => { try { setS(await call(`/m/${token}`)); setErr(null); } catch (e) { setErr((e as Error).message); } }, [token]);
  useEffect(() => { load(); preloadRoomScan(); }, [load]);
  const openCamera = async () => {
    setCamErr(null);
    try { setCam(await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false })); }
    catch { setCamErr("The camera could not be opened. Allow camera access for this page in your phone's browser settings, then try again."); }
  };
  useEffect(() => () => cam?.getTracks().forEach((t) => t.stop()), [cam]);
  useEffect(() => { if (video.current && cam) { video.current.srcObject = cam; video.current.play().catch(() => {}); } });

  if (err && !s) return <Shell><Alert tone="error" title="This link cannot be used">{err}</Alert></Shell>;
  if (!s) return <Shell><p className="flex items-center gap-2 text-slate-300"><Loader2 className="h-4 w-4 animate-spin" />Opening your check-in…</p></Shell>;
  const c = s.checkin;
  const nextRoom = c.need.room ? s.rooms.find((r) => !c.photos[r.kind]?.ok) : undefined;
  const idStep = c.need.id && !c.id_done;

  const saveId = async (r: IdCheckResult) => {
    setBusy(true);
    try { const out = await call(`/m/${token}/id`, r); setS({ ...s, checkin: out.checkin }); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const shoot = async (kind: string) => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    setBusy(true); setErr(null);
    try {
      const canvas = toCanvas(v, 1280);
      const counts = await countRoom(canvas);
      const out = await call(`/m/${token}/photo`, { kind, image: canvas.toDataURL("image/jpeg", 0.72),
        people: counts?.people ?? 0, phones: counts?.phones ?? 0, screens: counts?.screens ?? 0, books: counts?.books ?? 0 });
      setNote({ kind, counts, problem: out.problem });
      setS({ ...s, checkin: out.checkin });
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const finish = async () => {
    setBusy(true);
    try { const out = await call(`/m/${token}/done`, {}); setS({ ...s, checkin: out.checkin }); cam?.getTracks().forEach((t) => t.stop()); setCam(null); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <Shell>
      <div className="mb-4">
        <div className="flex items-center gap-2 text-xs font-medium text-teal-300"><Smartphone className="h-4 w-4" aria-hidden />Phone check-in</div>
        <h1 className="mt-1 text-xl font-semibold text-slate-50">{s.assessment}</h1>
        <p className="text-sm text-slate-400">{s.candidate}</p>
      </div>
      <ol className="mb-4 flex gap-2 text-xs">
        {c.need.id && <li className={`rounded-full px-2.5 py-1 ${c.id_done ? "bg-teal-500/20 text-teal-200" : "bg-slate-800 text-slate-200"}`}>{c.id_done ? "✓ " : "1 · "}ID</li>}
        {c.need.room && <li className={`rounded-full px-2.5 py-1 ${c.room_done ? "bg-teal-500/20 text-teal-200" : "bg-slate-800 text-slate-200"}`}>{c.room_done ? "✓ " : `${c.need.id ? 2 : 1} · `}Room scan</li>}
      </ol>
      {err && <Alert tone="error" className="mb-3">{err}</Alert>}

      {c.complete ? (
        <div className="rounded-xl border border-teal-500/40 bg-teal-500/10 p-5 text-center">
          <CheckCircle2 className="mx-auto h-10 w-10 text-teal-300" aria-hidden />
          <h2 className="mt-2 text-lg font-semibold text-slate-50">Check-in complete</h2>
          <p className="mt-2 text-sm text-slate-300">Now put this phone away, switched to silent and out of reach (behind you or in another room). Continue on your laptop: the Start button is unlocked there.</p>
        </div>
      ) : !cam ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <p className="text-sm text-slate-300">{idStep ? "First you photograph your ID with this phone's back camera. It is read on this phone; only a copy with the numbers hidden is sent." : "Next, photograph your room so the reviewer can see you are alone and have no other devices nearby."}</p>
          {camErr && <Alert tone="error" className="mt-3">{camErr}</Alert>}
          <Button variant="primary" className="mt-3 w-full" onClick={openCamera}><Camera className="h-4 w-4" aria-hidden />Open the camera</Button>
        </div>
      ) : idStep ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          {busy ? <p className="flex items-center gap-2 text-sm text-slate-300"><Loader2 className="h-4 w-4 animate-spin" />Saving…</p>
            : <IdCheck stream={cam} names={s.names} onDone={saveId} />}
        </div>
      ) : nextRoom ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <div className="flex items-baseline justify-between"><h2 className="font-semibold text-slate-50">{nextRoom.label}</h2>
            <span className="text-xs text-slate-400">{s.rooms.filter((r) => c.photos[r.kind]?.ok).length} of {s.rooms.length} done</span></div>
          <p className="mt-1 text-sm text-slate-300">{HINT[nextRoom.kind]}</p>
          <div className="relative mt-3 overflow-hidden rounded-lg bg-black"><video ref={video} muted playsInline className="w-full" aria-label="Camera preview" /></div>
          {note && note.kind === nextRoom.kind && note.problem && <Alert tone="error" className="mt-3" title="Please retake this photo">{note.problem}</Alert>}
          {note && note.kind !== nextRoom.kind && !note.problem && <p className="mt-2 text-xs text-teal-300">✓ {s.rooms.find((r) => r.kind === note.kind)?.label}: clear</p>}
          <Button variant="primary" className="mt-3 w-full" busy={busy} onClick={() => shoot(nextRoom.kind)}>{busy ? "Checking the photo…" : note?.kind === nextRoom.kind && note.problem ? <><RotateCcw className="h-4 w-4" aria-hidden />Retake</> : <><Camera className="h-4 w-4" aria-hidden />Take photo</>}</Button>
          <p className="mt-2 text-xs text-slate-500">Each photo is checked on this phone for other people and phones. Photos are kept with your attempt for the reviewer.</p>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-800 bg-slate-900 p-4">
          <ul className="space-y-1 text-sm">{(c.need.room ? s.rooms : [{ kind: "id", label: "ID photographed" }]).map((r) => <li key={r.kind} className="flex items-center gap-2 text-slate-200"><CheckCircle2 className="h-4 w-4 text-teal-300" aria-hidden />{r.label}</li>)}</ul>
          <Button variant="primary" className="mt-4 w-full" busy={busy} onClick={finish}><ShieldCheck className="h-4 w-4" aria-hidden />Finish check-in</Button>
        </div>
      )}
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return <main className="app-canvas min-h-full px-4 py-6"><div className="mx-auto max-w-md">{children}</div></main>;
}
