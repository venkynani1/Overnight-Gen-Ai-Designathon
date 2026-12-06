"use client";
/* HexaIQ's own hero animation, drawn live on a canvas (no video): a ribbon of thin light filaments that twists
   through itself as it flows across the screen, with a lime signal pulse running along a few strands.
   It runs on its own clock, not the scroll position, and stops drawing whenever it is off screen or the tab is
   hidden. With reduced motion it draws one still frame. */
import { useEffect, useRef } from "react";

type Props = { className?: string; density?: number; tilt?: number; centre?: number };

export function FilamentField({ className, density = 1, tilt = -0.22, centre = 0.56 }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const cv = ref.current!;
    const ctx = cv.getContext("2d", { alpha: true })!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let W = 0, H = 0, dpr = 1, raf = 0, visible = true, running = false, last = 0, t = 7;
    let N = 40, SEG = 96;
    let grad: CanvasGradient | null = null;

    const size = () => {
      const r = cv.getBoundingClientRect();
      dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      W = Math.max(1, r.width); H = Math.max(1, r.height);
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const small = W < 760;
      N = Math.round((small ? 28 : 54) * density); SEG = small ? 64 : 96;
      grad = ctx.createLinearGradient(0, 0, W, 0);
      grad.addColorStop(0, "rgba(64,92,255,0)");
      grad.addColorStop(0.18, "rgba(80,104,255,1)");
      grad.addColorStop(0.55, "rgba(150,128,255,1)");
      grad.addColorStop(0.85, "rgba(196,160,255,1)");
      grad.addColorStop(1, "rgba(196,160,255,0)");
    };

    // position of strand i at horizontal fraction u ∈ [0,1], time t
    const pt = (i: number, u: number, tt: number): [number, number] => {
      const x = -0.08 * W + u * 1.16 * W;
      const k = i / (N - 1) - 0.5;                                   // -0.5 … 0.5 across the ribbon
      const base = H * (centre + tilt * (u - 0.5));                  // the ribbon's spine, gently diagonal
      const wave = H * (0.09 * Math.sin(u * 4.6 + tt * 0.35) + 0.035 * Math.sin(u * 11.5 - tt * 0.52 + 1.3));
      const twist = Math.cos(u * 6.3 - tt * 0.42);                   // the ribbon turns through itself
      const width = H * (0.05 + 0.3 * Math.pow(Math.sin(Math.PI * Math.min(1, u * 1.15)), 1.6));
      const flutter = H * 0.006 * Math.sin(tt * 0.9 + i * 1.7 + u * 9);
      return [x, base + wave + k * width * twist + flutter];
    };

    const draw = (tt: number) => {
      ctx.clearRect(0, 0, W, H);
      ctx.globalCompositeOperation = "lighter";
      ctx.lineCap = "round";
      for (let i = 0; i < N; i++) {
        const edge = Math.abs(i / (N - 1) - 0.5) * 2;                // strands at the edges are fainter
        ctx.globalAlpha = 0.12 + 0.4 * (1 - edge) * (0.75 + 0.25 * Math.sin(tt * 0.6 + i));
        ctx.lineWidth = i % 7 === 3 ? 1.4 : 0.8;
        ctx.strokeStyle = grad!;
        ctx.beginPath();
        for (let s = 0; s <= SEG; s++) { const [x, y] = pt(i, s / SEG, tt); s ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
        ctx.stroke();
      }
      // soft bloom along the ribbon's core
      ctx.globalAlpha = 0.07; ctx.lineWidth = 26; ctx.strokeStyle = grad!;
      ctx.beginPath();
      for (let s = 0; s <= SEG; s++) { const [x, y] = pt((N - 1) / 2, s / SEG, tt); s ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }
      ctx.stroke();
      // signal pulses: lime sparks that travel along three strands
      if (!reduce) for (let p = 0; p < 3; p++) {
        const i = Math.round((N - 1) * (0.3 + 0.2 * p));
        const u = ((tt * 0.07 + p * 0.37) % 1.2) - 0.1;
        if (u < 0 || u > 1) continue;
        for (let tail = 0; tail < 14; tail++) {
          const uu = u - tail * 0.006; if (uu < 0) break;
          const [x, y] = pt(i, uu, tt);
          ctx.globalAlpha = (1 - tail / 14) * 0.85 * Math.sin(Math.PI * Math.min(1, Math.max(0, u)));
          ctx.fillStyle = "#d7f12c";
          ctx.beginPath(); ctx.arc(x, y, tail ? 1.1 : 2, 0, Math.PI * 2); ctx.fill();
        }
      }
      ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    };

    const loop = (now: number) => {
      if (!running) return;
      const dt = last ? Math.min(0.05, (now - last) / 1000) : 0; last = now;
      t += dt; draw(t);
      raf = requestAnimationFrame(loop);
    };
    const start = () => { if (running || reduce || !visible || document.hidden) return; running = true; last = 0; raf = requestAnimationFrame(loop); };
    const stop = () => { running = false; cancelAnimationFrame(raf); };

    size(); draw(t);
    const ro = new ResizeObserver(() => { size(); draw(t); }); ro.observe(cv);
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; visible ? start() : stop(); }); io.observe(cv);
    const vis = () => (document.hidden ? stop() : start());
    document.addEventListener("visibilitychange", vis);
    start();
    return () => { stop(); ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", vis); };
  }, [density, tilt, centre]);
  return <canvas ref={ref} className={className} aria-hidden />;
}
