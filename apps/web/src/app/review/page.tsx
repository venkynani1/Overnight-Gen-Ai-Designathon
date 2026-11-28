"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function Review() {
  const r = useRouter();
  useEffect(() => { r.replace("/admin/results"); }, [r]);
  return null;
}
