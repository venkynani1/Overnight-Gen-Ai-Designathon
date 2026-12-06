"use client";
/* Three-dimensional pieces in the same language as the hero: thin strands of light, drawn live on a 2D canvas
   with a real perspective projection (no meshes, no models). Each variant carries an idea from its section:
     weave  — a globe woven from light threads (the assessment: everything a candidate does, in one sitting)
     braid  — three strands twisting around each other: Build, Debug, Score
     ring   — the 100-point score: one strand per point, coloured by the part it belongs to
   Strands nearer the viewer are brighter; lime sparks travel along a few of them. Drawing stops off screen and in
   hidden tabs; reduced motion gets one still frame. */
import { useEffect, useRef } from "react";

type V3 = [number, number, number];
type Strand = { pts: (t: number) => V3[]; colour: string; width: number; alpha: number };
export type Variant = "weave" | "braid" | "ring";

const SCORE = [[40, "#338ced"], [10, "#e76624"], [30, "#00a888"], [20, "#d28e05"]] as const;

function strandsFor(v: Variant, small: boolean): { strands: Strand[]; spin: V3; tiltX: number; zoom: number; sparks: number[] } {
  const S: Strand[] = [];
  if (v === "weave") {
    const N = small ? 26 : 38, P = small ? 90 : 130;
    for (let i = 0; i < N; i++) {
      const tilt = (i / N) * Math.PI, phase = i * 2.399;          // golden-angle spread of great circles
      S.push({ colour: i % 9 === 4 ? "#c4b5fd" : i % 2 ? "#7b86ff" : "#9d8cff", width: i % 7 === 3 ? 1.3 : 0.8, alpha: 0.55,
        pts: (t) => Array.from({ length: P + 1 }, (_, k) => {
          const u = (k / P) * Math.PI * 2;
          const r = 1 + 0.07 * Math.sin(3 * u + t * 0.8 + phase) + 0.04 * Math.sin(7 * u - t * 0.6 + i);
          const x = Math.cos(u) * r, y = Math.sin(u) * r;           // circle in XY …
          const ct = Math.cos(tilt), st = Math.sin(tilt);           // … turned about the X axis
          const cp = Math.cos(phase), sp = Math.sin(phase);         // … then about the Y axis
          const y2 = y * ct, z2 = y * st;
          return [x * cp + z2 * sp, y2, -x * sp + z2 * cp] as V3;
        }) });
    }
    return { strands: S, spin: [0, 0.16, 0], tiltX: 0.35, zoom: 1, sparks: [3, 11, 22, 30] };
  }
  if (v === "braid") {
    const cols = ["#5b6cff", "#a78bfa", "#d7f12c"], per = small ? 7 : 11, P = small ? 110 : 170;
    for (let b = 0; b < 3; b++) for (let j = 0; j < per; j++) {
      const off = (j / per - 0.5) * 0.34, sp = j * 1.7;
      S.push({ colour: cols[b], width: j === (per >> 1) ? 1.5 : 0.8, alpha: b === 2 ? 0.75 : 0.6,
        pts: (t) => Array.from({ length: P + 1 }, (_, k) => {
          const x = -2.6 + (k / P) * 5.2;
          const env = Math.sin(Math.PI * (k / P));                 // strands gather at both ends
          const a = x * 1.35 + t * 0.55 + (b * Math.PI * 2) / 3;
          const R = 0.62 * env + 0.05;
          const wob = 0.05 * Math.sin(x * 4 + t * 1.3 + sp);
          return [x, Math.cos(a) * R + off * env * Math.cos(a + 1.2) + wob, Math.sin(a) * R + off * env * Math.sin(a + 1.2)] as V3;
        }) });
    }
    return { strands: S, spin: [0.05, 0, 0], tiltX: 0.25, zoom: 1.08, sparks: [per >> 1, per + (per >> 1), 2 * per + (per >> 1)] };
  }
  // ring: one loop per point, around a torus
  const P = small ? 26 : 34;
  let k0 = 0;
  for (const [n, colour] of SCORE) {
    for (let k = 0; k < n; k++) {
      const theta = ((k0 + k + 0.5) / 100) * Math.PI * 2, idx = k0 + k;
      S.push({ colour, width: 0.9, alpha: 0.7,
        pts: (t) => Array.from({ length: P + 1 }, (_, m) => {
          const phi = (m / P) * Math.PI * 2;
          const r = 0.34 + 0.05 * Math.sin(phi * 3 + t * 1.1 + idx * 0.31);
          const R = 1.45 + r * Math.cos(phi);
          return [R * Math.cos(theta), r * Math.sin(phi), R * Math.sin(theta)] as V3;
        }) });
    }
    k0 += n;
  }
  return { strands: S, spin: [0, 0.12, 0], tiltX: 1.05, zoom: 0.95, sparks: [] };
}

export function Filament3D({ variant, className, reveal = false }: { variant: Variant; className?: string; reveal?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d")!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let W = 1, H = 1, dpr = 1, raf = 0, running = false, visible = false, last = 0, t = 2, shown = reveal && !reduce ? 0 : 1;
    let px = 0, py = 0, tx = 0, ty = 0;
    let model = strandsFor(variant, false);
    const size = () => {
      const r = cv.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      W = Math.max(1, r.width); H = Math.max(1, r.height);
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      model = strandsFor(variant, W < 420);
    };
    const project = (p: V3, ry: number, rx: number): [number, number, number] => {
      let [x, y, z] = p;
      const cy = Math.cos(ry), sy = Math.sin(ry); [x, z] = [x * cy + z * sy, -x * sy + z * cy];
      const cx = Math.cos(rx), sx = Math.sin(rx); [y, z] = [y * cx - z * sx, y * sx + z * cx];
      const cam = 4.2, f = (Math.min(W, H) * 0.5 * model.zoom * 2.4) / (cam - z) * (variant === "braid" ? Math.min(1.25, W / H * 0.45) : 1);
      return [W / 2 + x * f, H / 2 + y * f, z];
    };
    const draw = () => {
      ctx.clearRect(0, 0, W, H);
      ctx.globalCompositeOperation = "lighter"; ctx.lineCap = "round"; ctx.lineJoin = "round";
      const ry = t * model.spin[1] + px * 0.5, rx = model.tiltX + t * model.spin[0] + py * 0.3;
      const count = Math.max(1, Math.round(model.strands.length * shown));
      for (let s = 0; s < count; s++) {
        const st = model.strands[s];
        const pts = st.pts(t).map((p) => project(p, ry, rx));
        // split each strand into short runs so the far side can be dimmer than the near side
        for (let a = 0; a < pts.length - 1; a += 6) {
          const b = Math.min(pts.length - 1, a + 6);
          const z = pts[(a + b) >> 1][2];
          ctx.globalAlpha = st.alpha * (0.22 + 0.78 * Math.min(1, Math.max(0, (z + 1.4) / 2.8)));
          ctx.strokeStyle = st.colour; ctx.lineWidth = st.width;
          ctx.beginPath(); ctx.moveTo(pts[a][0], pts[a][1]);
          for (let k = a + 1; k <= b; k++) ctx.lineTo(pts[k][0], pts[k][1]);
          ctx.stroke();
        }
      }
      if (!reduce) for (let i = 0; i < model.sparks.length; i++) {
        const st = model.strands[model.sparks[i]]; if (!st) continue;
        const pts = st.pts(t); const n = pts.length;
        const head = Math.floor(((t * 0.18 + i * 0.29) % 1) * n);
        for (let k = 0; k < 16; k++) {
          const p = pts[(head - k + n) % n]; const [x, y, z] = project(p, ry, rx);
          ctx.globalAlpha = (1 - k / 16) * (0.35 + 0.65 * Math.min(1, Math.max(0, (z + 1.2) / 2.4)));
          ctx.fillStyle = "#d7f12c"; ctx.beginPath(); ctx.arc(x, y, k ? 1.1 : 2.1, 0, Math.PI * 2); ctx.fill();
        }
      }
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    };
    const loop = (now: number) => {
      if (!running) return;
      const dt = last ? Math.min(0.05, (now - last) / 1000) : 0; last = now; t += dt;
      if (shown < 1) shown = Math.min(1, shown + dt / 1.6);          // the ring fills in, point by point
      px += (tx - px) * 0.05; py += (ty - py) * 0.05;
      draw(); raf = requestAnimationFrame(loop);
    };
    const start = () => { if (running || reduce || !visible || document.hidden) return; running = true; last = 0; raf = requestAnimationFrame(loop); };
    const stop = () => { running = false; cancelAnimationFrame(raf); };
    const move = (e: PointerEvent) => { tx = e.clientX / window.innerWidth - 0.5; ty = e.clientY / window.innerHeight - 0.5; };
    size(); draw();
    const ro = new ResizeObserver(() => { size(); draw(); }); ro.observe(cv);
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; visible ? start() : stop(); }, { rootMargin: "80px" }); io.observe(cv);
    const vis = () => (document.hidden ? stop() : start());
    document.addEventListener("visibilitychange", vis);
    window.addEventListener("pointermove", move, { passive: true });
    return () => { stop(); ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", vis); window.removeEventListener("pointermove", move); };
  }, [variant, reveal]);
  return <canvas ref={ref} className={className} aria-hidden />;
}
