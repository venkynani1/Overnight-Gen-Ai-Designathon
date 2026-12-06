import Link from "next/link";
import { Logo } from "./brand";

export function AuthFrame({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <div className="app-canvas relative flex min-h-full items-center justify-center px-6 py-12">
      <div className="hex-lattice lattice-fade pointer-events-none absolute inset-0 opacity-[0.08]" aria-hidden />
      <div className="relative w-full max-w-sm">
        <Link href="/" className="mb-8 inline-block"><Logo light /></Link>
        <div className="edge-lit rounded-2xl border border-slate-800 bg-slate-900/90 p-6 backdrop-blur">
          <h1 className="font-[family-name:var(--font-display)] text-2xl font-semibold tracking-[-0.02em] text-white">{title}</h1>
          {sub && <p className="mt-1.5 text-sm text-slate-400">{sub}</p>}
          <div className="mt-6">{children}</div>
        </div>
        <p className="mt-6 text-center text-sm text-slate-500"><Link href="/login" className="underline decoration-slate-600 underline-offset-4 hover:text-slate-300">Back to sign in</Link></p>
      </div>
    </div>
  );
}
