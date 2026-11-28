"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function Redirect() {
  const r = useRouter();
  useEffect(() => { r.replace("/admin/ai"); }, [r]);
  return null;
}
