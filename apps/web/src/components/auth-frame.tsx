import Link from "next/link";
import { Logo } from "./brand";

export function AuthFrame({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <div className="flex min-h-full items-center justify-center bg-slate-50 px-6 py-12">
      <div className="w-full max-w-sm">
        <Link href="/" className="mb-8 inline-block"><Logo /></Link>
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h1 className="text-xl font-bold tracking-tight text-navy">{title}</h1>
          {sub && <p className="mt-1 text-sm text-slate-600">{sub}</p>}
          <div className="mt-5">{children}</div>
        </div>
        <p className="mt-6 text-center text-sm text-slate-500"><Link href="/login" className="underline">Back to sign in</Link></p>
      </div>
    </div>
  );
}
