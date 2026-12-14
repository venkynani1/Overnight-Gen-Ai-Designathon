"use client";
/* Exam-integrity helpers that run in the candidate's browser. Each one is backed by a server check where the browser
   could be tampered with (see services/api/forgeiq/integrity_guard.py); none of them changes a score. */

type ScreenExt = Screen & { isExtended?: boolean; addEventListener?: (t: string, f: () => void) => void; removeEventListener?: (t: string, f: () => void) => void };

/** Second-display detection needs the Window Management API (Chrome and Edge 100+). */
export function screenCheckSupported(): boolean {
  return typeof window !== "undefined" && "isExtended" in (window.screen as ScreenExt);
}

/** true when more than one display is connected; null when the browser cannot tell. */
export function screensExtended(): boolean | null {
  return screenCheckSupported() ? !!(window.screen as ScreenExt).isExtended : null;
}

/** Calls back whenever a display is connected or removed (event where supported, plus a 3 s poll). */
export function watchScreens(cb: (extended: boolean) => void): () => void {
  if (!screenCheckSupported()) return () => {};
  const sc = window.screen as ScreenExt;
  let last = !!sc.isExtended;
  const fire = () => { const now = !!sc.isExtended; if (now !== last) { last = now; cb(now); } };
  sc.addEventListener?.("change", fire);
  const t = setInterval(fire, 3000);
  return () => { sc.removeEventListener?.("change", fire); clearInterval(t); };
}

/** In full screen, make Esc need a long press to leave (Keyboard Lock API, Chrome/Edge). Safe to call anywhere. */
export async function lockEscape(): Promise<boolean> {
  const kb = (navigator as any).keyboard;
  if (!kb?.lock || !document.fullscreenElement) return false;
  try { await kb.lock(["Escape"]); return true; } catch { return false; }
}

export async function enterFullscreen(): Promise<boolean> {
  try { await document.documentElement.requestFullscreen({ navigationUI: "hide" } as FullscreenOptions); } catch { return false; }
  await lockEscape();
  return true;
}

/** Docked developer tools shrink the page inside the window. Undocked tools cannot be seen; this is a signal, not proof. */
export function devtoolsSuspected(): boolean {
  const w = window.outerWidth - window.innerWidth, h = window.outerHeight - window.innerHeight;
  return w > 200 || h > 260;
}

const VIRTUAL = /obs|virtual|manycam|snap camera|xsplit|droidcam|epoccam|iriun|camo|mmhmm|vcam|newtek|ndi|splitcam|youcam/i;

/** The camera's device name, if it looks like software rather than hardware (OBS, ManyCam, phone-as-webcam apps). */
export function virtualCamera(stream: MediaStream): string | null {
  const label = stream.getVideoTracks()[0]?.label || "";
  return VIRTUAL.test(label) ? label.slice(0, 38) : null;
}

/** Detects the same attempt open in another tab or window of this browser. */
export function watchTabs(sessionId: string, onDuplicate: () => void): () => void {
  if (typeof BroadcastChannel === "undefined") return () => {};
  const ch = new BroadcastChannel(`hexaiq-attempt-${sessionId}`);
  const me = Math.random().toString(36).slice(2);
  ch.onmessage = (e) => {
    if (e.data?.from === me) return;
    if (e.data?.t === "hello") ch.postMessage({ t: "here", from: me });
    onDuplicate();
  };
  ch.postMessage({ t: "hello", from: me });
  return () => ch.close();
}

/** Counts keys typed into the prompt box (and text committed by an input-method editor). */
export function keyCounter() {
  let n = 0;
  return {
    onKeyDown(e: React.KeyboardEvent) { if (e.key.length === 1 || e.key === "Enter" || e.key === "Backspace" || e.key === "Delete") n++; },
    onComposition(e: React.CompositionEvent) { n += (e.data || "").length; },
    value() { return n; },
    reset() { n = 0; },
  };
}
