"use client";
import clsx from "clsx";
import { diffLines } from "diff";

/** Unified line diff. Added/removed lines carry +/- markers as well as colour. */
export function DiffView({ before, after, dark, maxH = "max-h-96" }: { before: string; after: string; dark?: boolean; maxH?: string }) {
  const parts = diffLines(before, after);
  if (before === after) return <div className="p-3 text-sm text-slate-500">No changes.</div>;
  return (
    <pre className={clsx("overflow-auto rounded-md border font-mono text-xs leading-5", maxH, dark ? "border-slate-300 bg-slate-50 text-slate-800" : "border-slate-800 bg-slate-950 text-slate-200")}>
      {parts.flatMap((p, i) => p.value.replace(/\n$/, "").split("\n").map((line, j) => (
        <div key={`${i}-${j}`} className={clsx("px-2", p.added && (dark ? "bg-emerald-900/50 text-emerald-100" : "bg-emerald-500/15 text-emerald-200"), p.removed && (dark ? "bg-red-900/50 text-red-100" : "bg-red-500/15 text-red-200"))}>
          <span className="mr-2 inline-block w-3 select-none opacity-70">{p.added ? "+" : p.removed ? "-" : " "}</span>{line || " "}
        </div>
      )))}
    </pre>
  );
}
