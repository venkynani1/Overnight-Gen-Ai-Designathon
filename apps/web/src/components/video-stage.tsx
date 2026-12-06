"use client";
/* Full-screen light-filament footage behind the landing page. One clip per section (fan → beam → hourglass →
   ribbon → iris); clips cross-fade with scroll, only the visible ones play, and with reduced motion the
   still posters are shown instead. Clips are screen-blended so their black backgrounds disappear. */
import { useEffect, useRef } from "react";

type Clip = { src: string; at: number[]; box: string; mask: string };
// `at` = the section indices (100vh each) where the clip is fully visible.
const CLIPS: Clip[] = [
  { src: "fan", at: [0], box: "left-0 top-1/2 h-[100vh] w-auto max-w-none -translate-y-1/2 max-md:left-[-30vw] max-md:opacity-70", mask: "linear-gradient(90deg,black 55%,transparent 98%)" },
  { src: "beam", at: [1], box: "left-1/2 top-1/2 w-[112vw] max-w-none -translate-x-1/2 -translate-y-1/2", mask: "radial-gradient(70% 70% at 50% 50%,black 55%,transparent 100%)" },
  { src: "hourglass", at: [2], box: "left-1/2 top-[36%] w-[108vw] max-w-none -translate-x-1/2 -translate-y-1/2", mask: "linear-gradient(180deg,transparent,black 18%,black 82%,transparent)" },
  { src: "ribbon", at: [3, 4], box: "left-1/2 top-1/2 w-[110vw] max-w-none -translate-x-1/2 -translate-y-1/2 max-md:w-[180vw]", mask: "radial-gradient(75% 70% at 50% 50%,black 60%,transparent 100%)" },
  { src: "iris", at: [5], box: "left-1/2 top-[34%] w-[min(110vw,1200px)] brightness-[1.35] max-w-none -translate-x-1/2 -translate-y-1/2", mask: "radial-gradient(50% 50% at 50% 55%,black 45%,transparent 100%)" },
];

export function VideoStage() {
  const refs = useRef<(HTMLDivElement | null)[]>([]);
  const vids = useRef<(HTMLVideoElement | null)[]>([]);
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    const update = () => {
      raf = 0;
      const p = window.scrollY / Math.max(1, window.innerHeight);
      CLIPS.forEach((c, i) => {
        const d = Math.min(...c.at.map((a) => Math.abs(p - a)));
        const w = Math.max(0, 1 - Math.max(0, d - 0.15) / 0.55);          // hold near its section, fade over ~half a screen
        const el = refs.current[i]; if (!el) return;
        el.style.opacity = String(w);
        el.style.transform = `translateY(${(p - c.at[0]) * -40}px)`;      // slight parallax
        const v = vids.current[i];
        if (v && !reduce) {
          if (w > 0.02 && v.paused) { v.preload = "auto"; v.play().catch(() => {}); }
          else if (w <= 0.02 && !v.paused) v.pause();
        }
      });
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(update); };
    update();
    window.addEventListener("scroll", onScroll, { passive: true }); window.addEventListener("resize", onScroll);
    return () => { window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); cancelAnimationFrame(raf); };
  }, []);
  return (
    <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden>
      {CLIPS.map((c, i) => (
        <div key={c.src} ref={(el) => { refs.current[i] = el; }} className="absolute inset-0 opacity-0 will-change-[opacity,transform]">
          <video ref={(el) => { vids.current[i] = el; }} className={`absolute mix-blend-screen ${c.box}`} style={{ WebkitMaskImage: c.mask, maskImage: c.mask }}
            src={`/landing/${c.src}.mp4`} poster={`/landing/${c.src}.jpg`} muted loop playsInline preload={i === 0 ? "auto" : "none"} autoPlay={false} />
        </div>
      ))}
    </div>
  );
}
