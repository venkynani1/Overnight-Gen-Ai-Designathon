"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { useState } from "react";
import { DemoDirector } from "@/components/demo-director";
import { Toaster } from "@/components/ui";

export default function Providers({ children }: { children: React.ReactNode }) {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 2000 } } }));
  return (
    <QueryClientProvider client={qc}>
      <MotionConfig reducedMotion="user">{children}<Toaster /><DemoDirector /></MotionConfig>
    </QueryClientProvider>
  );
}
