"use client";
import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

/* SEB's quit page: Safe Exam Browser closes itself (after asking) when it opens this address, which the exam's
   settings file names as its quit URL. Outside SEB the page just says the window can be closed. */
function Quit() {
  const reason = useSearchParams().get("reason");
  const title = reason === "expired" ? "This exam link has expired" : reason === "ended" ? "This assessment has ended" : "You can close Safe Exam Browser";
  const body = reason === "expired" ? "Exit Safe Exam Browser, then download a new exam file from your assessment page and open it again."
    : reason === "ended" ? "This attempt is already submitted or closed. Exit Safe Exam Browser; the hiring team will contact you about the next steps."
    : "Your assessment is finished. Exit Safe Exam Browser to return to your computer.";
  return (
    <div className="app-canvas grid min-h-full place-items-center px-4">
      <div className="max-w-md text-center">
        <h1 className="font-[family-name:var(--font-display)] text-2xl font-semibold text-white">{title}</h1>
        <p className="mt-3 text-slate-300">{body}</p>
        <p className="mt-6 text-sm text-slate-500">If Safe Exam Browser does not close by itself, use its Quit button (bottom right) or press Ctrl+Q.</p>
      </div>
    </div>
  );
}

export default function Page() {
  return <Suspense><Quit /></Suspense>;
}
