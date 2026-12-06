"use client";
/* The landing story: one continuous light-filament film, scrubbed by the scroll position (both directions),
   with HexaIQ's copy decoding in at the matching moments. The film's time eases toward the scroll target
   every frame, so it glides instead of jumping. Phones get a smaller encode. */
import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { Scramble } from "./scramble";

/** scroll (in viewport heights from the top of the stage) → film time (seconds). Holds are long, transitions short. */
const KEYS: [number, number][] = [[0, 0.35], [1, 2.6], [1.6, 4.4], [2.6, 6.8], [3.2, 8.4], [4.2, 10.6], [4.7, 11.8], [5.4, 12.8], [5.9, 13.8], [6.9, 15.5], [7.4, 16.1], [8.4, 17.8], [9, 19.05]];
export const STAGE_VH = 9;   // scroll length of the film, in viewport heights
const timeAt = (v: number) => {
  if (v <= KEYS[0][0]) return KEYS[0][1];
  for (let i = 1; i < KEYS.length; i++) {
    const [a, ta] = KEYS[i - 1], [b, tb] = KEYS[i];
    if (v <= b) { const k = (v - a) / (b - a); return ta + (tb - ta) * k; }
  }
  return KEYS[KEYS.length - 1][1];
};

export type Chapter = { from: number; to: number; place: string; align?: "left" | "center"; eyebrow: string; title: string; body?: React.ReactNode; extra?: React.ReactNode };

const Eyebrow = ({ children, center }: { children: string; center?: boolean }) => (
  <div className={clsx("mb-5 flex items-center gap-2 text-[10.5px] font-medium uppercase tracking-[0.22em] text-slate-300", center && "justify-center")}><span className="h-2 w-2 rounded-full border border-slate-300" aria-hidden />{children}</div>
);

export function StoryStage({ chapters, hero }: { chapters: Chapter[]; hero: React.ReactNode }) {
  const wrap = useRef<HTMLDivElement>(null);
  const video = useRef<HTMLVideoElement>(null);
  const blocks = useRef<(HTMLDivElement | null)[]>([]);
  const heroRef = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(-1);
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => { setSrc(window.innerWidth < 820 ? "/landing/story-sm.mp4" : "/landing/story.mp4"); }, []);
  useEffect(() => {
    const el = wrap.current!;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let cur = 0.35, raf = 0, shown = -2;
    const tick = () => {
      raf = requestAnimationFrame(tick);
      const top = el.getBoundingClientRect().top, vh = window.innerHeight;
      const s = Math.max(0, -top / vh);                         // viewport heights scrolled into the stage
      const target = timeAt(s);
      cur = reduce ? target : cur + (target - cur) * 0.14;
      const v = video.current;
      if (v && v.readyState >= 1 && Math.abs(v.currentTime - cur) > 0.012) { try { v.currentTime = Math.min(cur, (v.duration || 19.1) - 0.05); } catch { /* not seekable yet */ } }
      // copy: fade each chapter in and out across its window
      let now = -1;
      chapters.forEach((c, i) => {
        const fadeIn = Math.min(1, Math.max(0, (s - c.from) / 0.25)), fadeOut = Math.min(1, Math.max(0, (c.to - s) / 0.25));
        const o = Math.min(fadeIn, fadeOut), b = blocks.current[i];
        if (b) { b.style.opacity = String(o); b.style.transform = `translateY(${(1 - o) * (s < c.from + 0.3 ? 18 : -18)}px)`; b.style.pointerEvents = o > 0.5 ? "auto" : "none"; }
        if (o > 0.35) now = i;
      });
      if (heroRef.current) { const o = Math.max(0, 1 - s / 0.8); heroRef.current.style.opacity = String(o); heroRef.current.style.transform = `translateY(${-s * 60}px)`; heroRef.current.style.pointerEvents = o > 0.5 ? "auto" : "none"; }
      if (now !== shown) { shown = now; setActive(now); }
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [chapters]);
  return (
    <div ref={wrap} className="relative" style={{ height: `${(STAGE_VH + 1) * 100}vh` }}>
      <div className="sticky top-0 h-[100vh] overflow-hidden">
        {src && <video ref={video} src={src} poster="/landing/story.jpg" muted playsInline preload="auto" aria-hidden
          className="absolute inset-0 h-full w-full object-cover max-md:object-[22%_50%]" />}
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_80%_at_50%_50%,transparent_55%,rgba(3,4,10,0.75))]" aria-hidden />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-40 bg-gradient-to-b from-transparent to-[#03040a]" aria-hidden />
        <div ref={heroRef} className="absolute inset-0">{hero}</div>
        {chapters.map((c, i) => (
          <div key={c.title} ref={(el) => { blocks.current[i] = el; }} className={clsx("absolute opacity-0 will-change-[opacity,transform]", c.place)}>
            <div className={clsx("relative isolate", c.align === "center" && "text-center")}>
              <span className="pointer-events-none absolute -inset-x-16 -inset-y-12 -z-10 bg-[radial-gradient(closest-side,rgba(3,4,10,0.78),rgba(3,4,10,0.45)_60%,transparent)]" aria-hidden />
              <Eyebrow center={c.align === "center"}>{c.eyebrow}</Eyebrow>
              <h2 className={clsx("text-[clamp(1.9rem,3.4vw,3.1rem)] font-medium leading-[1.06] tracking-[-0.035em] text-white", c.align === "center" ? "mx-auto max-w-[22ch]" : "max-w-[20ch]")}>
                <Scramble text={c.title} active={active === i} duration={1000} /></h2>
              {c.body && <div className={clsx("mt-5 max-w-[46ch] text-[15px] leading-relaxed text-slate-300", c.align === "center" && "mx-auto")}>{c.body}</div>}
              {c.extra}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
