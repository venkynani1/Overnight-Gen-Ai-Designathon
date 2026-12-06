"use client";
/* A read-only scorecard shared by a company (for example into its applicant-tracking system). No email, prompts, code or images. */
import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { Logo } from "@/components/brand";
import { LegalLinks } from "@/components/legal/legal-page";
import { api, ApiError } from "@/lib/api";

const PART: Record<string, string> = { PROMPT_QUALITY: "Prompt quality", PROMPT_IMPROVEMENT: "Prompt improvement", TEST_CASES: "Build tests", DEBUG_TEST_CASES: "Debug tests" };
const DEC: Record<string, string> = { SHORTLISTED: "Shortlisted", HIRED: "Hired", REJECTED: "Not progressed", ON_HOLD: "On hold" };

export default function Shared() {
  const { token } = useParams<{ token: string }>();
  const q = useQuery({ queryKey: ["share", token], queryFn: () => api(`/share/${token}`), retry: false });
  const d = q.data;
  return (
    <div className="min-h-full bg-[#f6f7fb] text-[#1d2340]">
      <main id="main" className="mx-auto max-w-3xl px-5 py-10">
        <Logo size="sm" />
        {q.isLoading ? <p className="mt-8">Loading…</p> : q.error ? <p role="alert" className="mt-8 rounded-md bg-white p-4">{(q.error as ApiError).message}</p> : d && (<>
          <p className="mt-8 text-sm text-[#4a5280]">{d.company} · {d.assessment}</p>
          <h1 className="mt-1 text-3xl font-semibold text-[#11163a]">{d.candidate}</h1>
          <div className="mt-4 flex flex-wrap items-end gap-6">
            <div><div className="text-5xl font-semibold tabular-nums text-[#11163a]">{d.total ?? "—"}</div><div className="text-sm text-[#4a5280]">out of 100 · pass mark {d.pass_mark}</div></div>
            {d.decision && <div className="rounded-full bg-[#e6e9ff] px-3 py-1 text-sm font-medium text-[#1f2a9e]">{DEC[d.decision] || d.decision}</div>}
          </div>
          {d.problems.map((p: any) => (
            <section key={p.title} className="mt-8 rounded-xl border border-[#e3e6f2] bg-white p-5">
              <h2 className="text-lg font-semibold text-[#11163a]">{p.title}<span className="ml-2 text-base font-normal tabular-nums text-[#4a5280]">{p.total ?? "not scored"}</span></h2>
              {p.review_status === "REVIEW_REQUIRED" && <p className="mt-1 text-sm text-[#6b4a00]">Prompt marks were produced automatically and have not been confirmed by a reviewer yet.</p>}
              <table className="mt-3 w-full text-left text-sm"><thead><tr className="border-b border-[#e3e6f2] [&>th]:py-2 [&>th]:text-[#11163a]"><th scope="col">Part</th><th scope="col">What was assessed</th><th scope="col" className="text-right">Points</th></tr></thead>
                <tbody>{p.criteria.map((c: any, i: number) => (
                  <tr key={i} className="border-b border-[#eef0f7] align-top"><td className="py-2 pr-3 whitespace-nowrap">{PART[c.component] || c.component}</td>
                    <td className="py-2 pr-3"><div className="font-medium">{c.dimension}</div><div className="text-[#4a5280]">{c.rationale}</div></td>
                    <td className="py-2 text-right tabular-nums">{c.points} / {c.max}</td></tr>))}</tbody></table>
            </section>))}
          <p className="mt-6 text-sm text-[#4a5280]">Read-only link shared by {d.company}; it stops working on {new Date(d.expires_at).toLocaleDateString()}.</p>
        </>)}
        <LegalLinks className="mt-10 text-sm text-[#3346c8]" />
      </main>
    </div>
  );
}
