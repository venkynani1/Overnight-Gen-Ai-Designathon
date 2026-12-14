"use client";
import { CheckCircle2, IdCard, RotateCcw, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createFaceId } from "@/lib/faceid";
import { ID_TYPES, type IdScan, type IdType, preloadIdScan, scanId } from "@/lib/idscan";
import { Alert, Button } from "./ui";

export type IdCheckResult = {
  id_type: IdType; name_on_id: string; number_last4: string; masked_image: string;
  id_face_embedding: number[] | null; qr_data: string | null; ocr_confidence: number;
};

/** Show a government ID to the camera (or upload a photo of it). Read on this device; only a masked copy is sent. */
export function IdCheck({ stream, names, onDone }: { stream: MediaStream; names: string[]; onDone: (r: IdCheckResult) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [type, setType] = useState<IdType | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [scan, setScan] = useState<(IdScan & { embedding: number[] | null }) | null>(null);

  useEffect(() => { preloadIdScan(); }, []);
  useEffect(() => { if (video.current && type && !scan) { video.current.srcObject = stream; video.current.play().catch(() => {}); } }, [stream, type, scan]);

  const process = async (draw: (c: HTMLCanvasElement) => void) => {
    if (!type) return;
    setBusy(true); setErr(null);
    try {
      const c = document.createElement("canvas");
      draw(c);
      const s = await scanId(c, type, names);
      let embedding: number[] | null = null;
      if (s.faceBox) embedding = await createFaceId().describeImage(c, s.faceBox);
      if (!s.nameOnId && !s.faceBox) { setErr("We couldn't read the card. Hold it closer and flat, with light on it, and try again."); return; }
      setScan({ ...s, embedding });
    } catch {
      setErr("Reading the ID failed. Try again, or upload a photo of the card instead.");
    } finally { setBusy(false); }
  };
  const capture = () => process((c) => {
    const v = video.current!;
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext("2d", { willReadFrequently: true })!.drawImage(v, 0, 0);
  });
  const upload = (f: File | undefined) => {
    if (!f) return;
    if (!/^image\/(jpeg|png|webp)$/.test(f.type) || f.size > 12_000_000) { setErr("Upload a JPEG or PNG photo of the card (up to 12 MB)."); return; }
    const img = new Image();
    img.onload = () => process((c) => {
      const k = Math.min(1, 2400 / Math.max(img.width, img.height));
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d", { willReadFrequently: true })!.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
    });
    img.src = URL.createObjectURL(f);
  };

  if (!type) return (
    <div>
      <p className="text-sm text-slate-300">Choose the government photo ID you will show. Any one of these is accepted; Aadhaar is not required.</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        {ID_TYPES.map((t) => (
          <button key={t.id} type="button" onClick={() => setType(t.id)} className="flex items-start gap-3 rounded-lg border border-slate-700 p-3 text-left hover:border-teal-400 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-300">
            <IdCard className="mt-0.5 h-5 w-5 shrink-0 text-teal-300" aria-hidden /><span><span className="block font-medium text-slate-100">{t.label}</span><span className="text-xs text-slate-400">{t.hint}</span></span>
          </button>))}
      </div>
    </div>
  );

  const label = ID_TYPES.find((t) => t.id === type)!.label;
  if (scan) {
    const nameOk = scan.nameScore >= 0.8;
    return (
      <div>
        <p className="text-sm text-slate-300">This is the copy that will be kept for the reviewer. Numbers are hidden{type === "AADHAAR" ? " except the last 4 digits of your Aadhaar" : ""}.</p>
        <img src={scan.maskedImage} alt={`Your ${label} with numbers hidden`} className="mt-3 max-h-64 rounded-lg border border-slate-700" />
        <dl className="mt-3 grid gap-1 text-sm">
          <div className="flex gap-2"><dt className="text-slate-400">Name read from the card:</dt><dd className={nameOk ? "text-teal-200" : "text-amber-200"}>{scan.nameOnId || "not found"}{nameOk ? " (matches)" : ""}</dd></div>
          <div className="flex gap-2"><dt className="text-slate-400">Photo on the card:</dt><dd>{scan.faceBox ? "found" : "not found"}</dd></div>
          {type === "AADHAAR" && <div className="flex gap-2"><dt className="text-slate-400">QR code:</dt><dd>{scan.qr ? "read" : scan.qrNote}</dd></div>}
        </dl>
        {!nameOk && <Alert tone="warn" className="mt-3">The name on the card doesn't clearly match the name you were invited with. You can retake the photo, or continue and a reviewer will check it.</Alert>}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => onDone({ id_type: type, name_on_id: scan.nameOnId, number_last4: scan.last4, masked_image: scan.maskedImage,
            id_face_embedding: scan.embedding, qr_data: scan.qr, ocr_confidence: Math.round(scan.confidence) })}><CheckCircle2 className="h-4 w-4" aria-hidden />Use this ID</Button>
          <Button variant="ghost" onClick={() => setScan(null)}><RotateCcw className="h-4 w-4" aria-hidden />Retake</Button>
        </div>
      </div>
    );
  }
  return (
    <div>
      <p className="text-sm text-slate-300">Hold your {label} close to the camera so it fills the frame, photo side towards the camera, with light on it and no glare. Keep your fingers off the name and photo.</p>
      <div className="relative mt-3 overflow-hidden rounded-lg border border-slate-700 bg-black">
        <video ref={video} muted playsInline className="w-full" aria-label="Camera preview for your ID" />
        <div className="pointer-events-none absolute inset-[12%] rounded-xl border-2 border-dashed border-teal-300/80" aria-hidden />
      </div>
      {err && <Alert tone="error" className="mt-3">{err}</Alert>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="primary" busy={busy} onClick={capture}>{busy ? "Reading the card…" : "Capture ID"}</Button>
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-sm text-slate-200 hover:bg-slate-800 focus-within:outline focus-within:outline-2 focus-within:outline-teal-300">
          <Upload className="h-4 w-4" aria-hidden />Upload a photo instead
          <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={busy} onChange={(e) => upload(e.target.files?.[0])} />
        </label>
        <Button variant="ghost" disabled={busy} onClick={() => { setType(null); setErr(null); }}>Choose a different ID</Button>
      </div>
      <p className="mt-2 text-xs text-slate-500">The card is read on this computer. Only a copy with the numbers hidden is sent, and it is deleted with your other identity data after the retention period.</p>
    </div>
  );
}
