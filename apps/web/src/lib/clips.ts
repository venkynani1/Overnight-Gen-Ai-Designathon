"use client";
/* Evidence clips. The camera (and microphone, when the assessment uses it) is recorded in rolling segments of about
   12 seconds that stay in this browser's memory and are thrown away. Only when a high-severity signal fires does the
   current segment carry on for 5 more seconds and get uploaded: so a clip shows the moments before and after the
   event (about 5 to 17 seconds). At most 10 clips per attempt. */
export type Clips = { flag: (type: string) => void; stop: () => void };

export function startClips(stream: MediaStream, upload: (video: Blob, type: string, seconds: number) => void, max = 10): Clips | null {
  if (typeof MediaRecorder === "undefined") return null;
  const mime = ["video/webm;codecs=vp8,opus", "video/webm;codecs=vp8", "video/webm"].find((m) => MediaRecorder.isTypeSupported(m));
  if (!mime) return null;
  let rec: MediaRecorder | null = null, chunks: Blob[] = [], started = 0, pending: string | null = null, sent = 0, stopped = false;
  let rotate: ReturnType<typeof setTimeout> | undefined;
  const begin = () => {
    if (stopped || !stream.getVideoTracks().some((t) => t.readyState === "live")) return;
    chunks = [];
    try { rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 250_000, audioBitsPerSecond: 32_000 }); } catch { rec = null; return; }
    rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    rec.onstop = () => {
      const type = pending; pending = null;
      if (type && sent < max && chunks.length) { sent++; upload(new Blob(chunks, { type: "video/webm" }), type, Math.max(1, Math.round((Date.now() - started) / 1000))); }
      begin();
    };
    rec.start(1000);
    started = Date.now();
    clearTimeout(rotate);
    rotate = setTimeout(() => { if (!pending && rec?.state === "recording") rec.stop(); }, 12_000);
  };
  begin();
  return {
    flag(type) {
      if (pending || sent >= max || !rec || rec.state !== "recording") return;
      pending = type;
      clearTimeout(rotate);
      setTimeout(() => { if (rec?.state === "recording") rec.stop(); }, 5_000);   // keep 5 s after the event
    },
    stop() { stopped = true; clearTimeout(rotate); pending = null; if (rec?.state === "recording") rec.stop(); },
  };
}

export const blobToDataUrl = (b: Blob) => new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = bad; r.readAsDataURL(b); });
