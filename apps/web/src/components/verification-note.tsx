"use client";
import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, NotebookPen } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "@/lib/api";
import { Button, toast } from "@/components/ui";

/** The one optional, unsent BUILD note (spec: first-pass success is scored fairly). It uses no prompt and calls no
 * model; it is frozen when the BUILD passes, and is graded for Prompt Improvement like a refinement prompt. */
export function VerificationNote({ sessionId, saved, disabled, onPaste, variant = "panel" }: {
  sessionId: string; saved?: { text: string } | null; disabled?: boolean;
  onPaste?: (e: React.SyntheticEvent) => void; variant?: "panel" | "dialog";
}) {
  const qc = useQueryClient();
  const [text, setText] = useState(saved?.text ?? "");
  const [open, setOpen] = useState(variant === "dialog");
  const [busy, setBusy] = useState(false);
  const seeded = useRef(!!saved);
  useEffect(() => { if (saved && !seeded.current) { seeded.current = true; setText(saved.text); } }, [saved]);
  const changed = text.trim() !== (saved?.text ?? "").trim();

  const save = async () => {
    setBusy(true);
    try {
      await api(`/sessions/${sessionId}/drafts`, { body: { text } });
      qc.invalidateQueries({ queryKey: ["messages", sessionId] });
      toast("Verification note saved. It was not sent to the AI and used no prompt.", "ok");
      if (variant === "panel") setOpen(false);
    } catch (e) { toast((e as ApiError).message, "warn", 7000); } finally { setBusy(false); }
  };

  const box = (
    <>
      <textarea rows={variant === "dialog" ? 4 : 5} value={text} onChange={(e) => setText(e.target.value)} disabled={disabled || busy} maxLength={4000}
        onPaste={onPaste} onDrop={onPaste} aria-label="Verification note"
        placeholder="For example: All public tests pass. Before submitting I would also check an empty list, a single item and duplicate values, and confirm the output order. No change needed because…"
        className="mt-2 block w-full resize-none rounded-lg border border-amber-300/30 bg-slate-950 p-2.5 text-[13px] leading-relaxed text-slate-100 placeholder:text-slate-500 focus:border-amber-300 focus:outline-none disabled:cursor-not-allowed" />
      <div className="mt-2 flex items-center gap-2">
        <span className="text-[11px] text-slate-500">{saved && !changed ? "Saved" : text.length ? `${text.length.toLocaleString()} / 4,000` : "Not saved yet"}</span>
        <Button size="sm" className="ml-auto" busy={busy} disabled={disabled || !text.trim() || !changed} onClick={save}
          reason={disabled ? "The note is frozen once the BUILD passes" : !text.trim() ? "Write the note first" : "No changes to save"}>
          {saved ? "Update note" : "Save note"}</Button>
      </div>
    </>
  );

  if (variant === "dialog") return (
    <div className="rounded-xl border border-amber-300/35 bg-amber-300/[0.07] p-3">
      <div className="flex items-center gap-2 text-sm font-medium text-amber-100"><NotebookPen className="h-4 w-4" aria-hidden />You have not written a verification note</div>
      <p className="mt-1 text-xs leading-relaxed text-slate-300">Prompt Improvement is worth 10 marks. If your code already works, this note is how you earn them: say how you would check it, which edge cases matter, or why no change is needed. It is locked once the BUILD passes.</p>
      {box}
    </div>
  );

  return (
    <div className={clsx("mb-2.5 rounded-xl border p-2.5 short:mb-1.5 short:py-1.5", saved ? "border-slate-700 bg-slate-900" : "border-amber-300/40 bg-amber-300/[0.07]")}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full items-center gap-2 text-left">
        {saved ? <Check className="h-4 w-4 shrink-0 text-lime" aria-hidden /> : <NotebookPen className="h-4 w-4 shrink-0 text-amber-200" aria-hidden />}
        <span className="min-w-0 flex-1">
          <span className={clsx("block text-[13px] font-medium", saved ? "text-slate-200" : "text-amber-100")}>{saved ? "Verification note saved" : "Verification note (up to 10 marks)"}</span>
          <span className="block text-[11px] leading-snug text-slate-400 short:hidden">{saved ? "You can edit it until the BUILD passes." : "Not sent to the AI and uses no prompt. Needed for Prompt Improvement if your code passes first time."}</span>
        </span>
        <span className="shrink-0 text-[11px] text-slate-400">{open ? "Hide" : saved ? "Edit" : "Write"}</span>
      </button>
      {open && box}
    </div>
  );
}
