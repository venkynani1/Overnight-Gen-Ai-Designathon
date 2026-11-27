"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { homeFor, loadMe } from "@/lib/api";
import { Spinner } from "@/components/ui";

export default function Home() {
  const router = useRouter();
  useEffect(() => { loadMe().then((m) => router.replace(homeFor(m.user.role))).catch(() => router.replace("/login")); }, [router]);
  return <Spinner />;
}
