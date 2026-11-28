"use client";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function Emails() {
  const r = useRouter();
  useEffect(() => { r.replace("/admin/invitations?tab=template"); }, [r]);
  return null;
}
