"use client";
/* Text that decodes from random glyphs into the real words when it scrolls into view.
   Screen readers get the real text immediately; with reduced motion it simply appears. */
import { useEffect, useRef, useState } from "react";

const GLYPHS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ{}[]<>/\\=+*#%01";

/** `active` (optional) drives it from outside: it decodes every time `active` turns true, instead of on first view. */
export function Scramble({ text, className, duration = 1100, delay = 0, active }: { text: string; className?: string; duration?: number; delay?: number; active?: boolean }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [out, setOut] = useState(text);
  const [started, setStarted] = useState(false);
  const [run, setRun] = useState(0);
  useEffect(() => {
    if (active === undefined || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (active) { setStarted(true); setRun((r) => r + 1); } else { setStarted(false); setOut(text.replace(/\S/g, " ")); }
  }, [active, text]);
  useEffect(() => {
    if (active !== undefined || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    setOut(text.replace(/\S/g, " "));
    const el = ref.current; if (!el) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setStarted(true); io.disconnect(); } }, { threshold: 0.4 });
    io.observe(el); return () => io.disconnect();
  }, [text]);
  useEffect(() => {
    if (!started) return;
    const at = [...text].map((_, i) => delay + (i / text.length) * duration * 0.75 + Math.random() * duration * 0.25);
    const t0 = performance.now(); let raf = 0;
    const tick = (now: number) => {
      const e = now - t0; let done = true;
      setOut([...text].map((ch, i) => {
        if (ch === " " || e >= at[i]) return ch;
        done = false;
        return e < delay ? " " : GLYPHS[(Math.random() * GLYPHS.length) | 0];
      }).join(""));
      if (!done) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [started, run, text, duration, delay]);
  return <span ref={ref} className={className}><span className="sr-only">{text}</span><span aria-hidden className="whitespace-pre-wrap">{out}</span></span>;
}
