"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { DemoDirector } from "@/components/demo-director";

export default function Providers({ children }: { children: React.ReactNode }) {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 2000 } } }));
  return <QueryClientProvider client={qc}>{children}<DemoDirector /></QueryClientProvider>;
}
