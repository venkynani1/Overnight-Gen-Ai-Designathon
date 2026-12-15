"use client";
import { CheckCircle2, IdCard, RotateCcw, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createFaceId } from "@/lib/faceid";
import { ID_TYPES, type IdScan, type IdType, guideBox, isSecureQr, preloadIdScan, readQr, scanId } from "@/lib/idscan";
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
  const [step, setStep] = useState("");
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);
  const [back, setBack] = useState(false);   // scanning the back of an Aadhaar for its QR code
  // a sharp frame matters more for reading a card than for watching a face: ask the camera for HD while the ID is read
  useEffect(() => {
    const t = stream.getVideoTracks()[0];
    if (!t?.applyConstraints) return;
    const before = t.getSettings();
    t.applyConstraints({ width: { ideal: 1920 }, height: { ideal: 1080 } }).catch(() => {});
    return () => { if (before.width && before.height) t.applyConstraints({ width: { ideal: before.width }, height: { ideal: before.height } }).catch(() => {}); };
  }, [stream]);

  useEffect(() => { preloadIdScan(); }, []);
  useEffect(() => { if (video.current && type && (!scan || back)) { video.current.srcObject = stream; video.current.play().catch(() => {}); } }, [stream, type, scan, back]);

  const process = async (draw: (c: HTMLCanvasElement) => void, fromGuide: boolean) => {
    if (!type) return;
    setBusy(true); setErr(null);
    try {
      const c = document.createElement("canvas");
      draw(c);
      if (back && scan) {   // the back of an Aadhaar: only its QR code is needed
        setStep("Looking for the QR code…");
        const q = await readQr(c).catch(() => null);
        if (q && isSecureQr(q.text)) { setScan({ ...scan, qr: q.text, qrNote: null }); setBack(false); }
        else setErr(q ? "This QR is the older Aadhaar format, which is not signed. You can continue without it." : "The QR code could not be read. Hold the back of the card inside the frame, closer and without glare, and try again.");
        return;
      }
      const s = await scanId(c, type, names, fromGuide, setStep);
      let embedding: number[] | null = null;
      if (s.faceBox && s.card) embedding = await createFaceId().describeImage(s.card, s.faceBox);
      if (!s.nameOnId && !s.faceBox) { setErr("We couldn't read the card. Hold it closer and flat, with light on it, and try again."); return; }
      setScan({ ...s, embedding });
    } catch {
      setErr("Reading the ID failed. Try again, or upload a photo of the card instead.");
    } finally { setBusy(false); setStep(""); }
  };
  const capture = () => process((c) => {
    const v = video.current!;
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext("2d", { willReadFrequently: true })!.drawImage(v, 0, 0);
  }, true);
  const upload = (f: File | undefined) => {
    if (!f) return;
    if (!/^image\/(jpeg|png|webp)$/.test(f.type) || f.size > 12_000_000) { setErr("Upload a JPEG or PNG photo of the card (up to 12 MB)."); return; }
    const img = new Image();
    img.onload = () => process((c) => {
      const k = Math.min(1, 2400 / Math.max(img.width, img.height));
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d", { willReadFrequently: true })!.drawImage(img, 0, 0, c.width, c.height);
      URL.revokeObjectURL(img.src);
    }, false);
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
  if (scan && !back) {
    const nameOk = scan.nameScore >= 0.8;
    return (
      <div>
        <p className="text-sm text-slate-300">This is the copy that will be kept for the reviewer. Numbers are hidden{type === "AADHAAR" ? " except the last 4 digits of your Aadhaar" : ""}.</p>
        <img src={scan.maskedImage} alt={`Your ${label} with numbers hidden`} className="mt-3 max-h-64 rounded-lg border border-slate-700" />
        <dl className="mt-3 grid gap-1 text-sm">
          <div className="flex gap-2"><dt className="text-slate-400">Name read from the card:</dt><dd className={nameOk ? "text-teal-200" : "text-amber-200"}>{scan.nameOnId || "not found"}{nameOk ? " (matches)" : ""}</dd></div>
          <div className="flex gap-2"><dt className="text-slate-400">Photo on the card:</dt><dd>{scan.faceBox ? "found" : "not found"}</dd></div>
          {type === "AADHAAR" && <div className="flex gap-2"><dt className="text-slate-400">QR code:</dt><dd>{scan.qr ? "read (signed Aadhaar QR)" : scan.qrNote}</dd></div>}
          <div className="flex gap-2"><dt className="text-slate-400">ID number:</dt><dd>{scan.last4 ? `read (ends ${scan.last4})` : "not read"}</dd></div>
        </dl>
        {!nameOk && <Alert tone="warn" className="mt-3">The name on the card doesn't clearly match the name you were invited with. You can retake the photo, or continue and a reviewer will check it.</Alert>}
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="primary" onClick={() => onDone({ id_type: type, name_on_id: scan.nameOnId, number_last4: scan.last4, masked_image: scan.maskedImage,
            id_face_embedding: scan.embedding, qr_data: scan.qr, ocr_confidence: Math.round(scan.confidence) })}><CheckCircle2 className="h-4 w-4" aria-hidden />Use this ID</Button>
          {type === "AADHAAR" && !scan.qr && <Button onClick={() => { setBack(true); setErr(null); }}>Scan the back for the QR code</Button>}
          <Button variant="ghost" onClick={() => setScan(null)}><RotateCcw className="h-4 w-4" aria-hidden />Retake</Button>
        </div>
      </div>
    );
  }
  return (
    <div>
      <p className="text-sm text-slate-300">{back ? <>Turn your Aadhaar over and fit the <strong>back</strong>, with the QR code, inside the frame. Hold it flat and still, without glare.</>
        : <>Fit the <strong>front</strong> of your {label} inside the frame, photo side to the camera, with light on it and no glare. Keep your fingers off the name, number and photo.</>}</p>
      <div className="relative mt-3 overflow-hidden rounded-lg border border-slate-700 bg-black">
        <video ref={video} muted playsInline className="w-full" aria-label="Camera preview for your ID"
          onLoadedMetadata={(e) => setDims({ w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight })} onResize={(e) => setDims({ w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight })} />
        {dims && (() => { const g = guideBox(dims.w, dims.h); return (
          // the same box the photo is cropped to: what is inside the frame is what gets read
          <div className="pointer-events-none absolute rounded-xl border-2 border-teal-300 shadow-[0_0_0_9999px_rgba(2,6,23,0.55)]" aria-hidden
            style={{ left: `${(g.x / dims.w) * 100}%`, top: `${(g.y / dims.h) * 100}%`, width: `${(g.w / dims.w) * 100}%`, height: `${(g.h / dims.h) * 100}%` }} />); })()}
      </div>
      {busy && step && <p className="mt-2 text-sm text-teal-200" role="status">{step}</p>}
      {err && <Alert tone="error" className="mt-3">{err}</Alert>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="primary" busy={busy} onClick={capture}>{busy ? "Reading the card…" : back ? "Capture the back" : "Capture ID"}</Button>
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-md px-3 py-2 text-sm text-slate-200 hover:bg-slate-800 focus-within:outline focus-within:outline-2 focus-within:outline-teal-300">
          <Upload className="h-4 w-4" aria-hidden />Upload a photo instead
          <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" disabled={busy} onChange={(e) => upload(e.target.files?.[0])} />
        </label>
        {back ? <Button variant="ghost" disabled={busy} onClick={() => { setBack(false); setErr(null); }}>Skip the QR code</Button>
          : <Button variant="ghost" disabled={busy} onClick={() => { setType(null); setErr(null); }}>Choose a different ID</Button>}
      </div>
      <p className="mt-2 text-xs text-slate-500">The card is read on this computer. Only a copy with the numbers hidden is sent, and it is deleted with your other identity data after the retention period.</p>
    </div>
  );
}
