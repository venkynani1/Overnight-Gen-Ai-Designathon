import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/bricolage-grotesque";
import "@fontsource-variable/jetbrains-mono";
import "./globals.css";
import Providers from "./providers";

export const metadata: Metadata = { title: "HexaIQ — hire people who build with AI", description: "AI-assisted coding assessments: candidates build with an AI that cannot see the problem, then fix a planted bug by hand." };
export const viewport = { themeColor: "#060a1f", colorScheme: "dark" as const };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="theme-light"><a href="#main" className="sr-only z-[100] rounded-md bg-white px-4 py-2 font-medium text-[#11163a] focus:not-sr-only focus:fixed focus:left-3 focus:top-3">Skip to main content</a><Providers>{children}</Providers></body>
    </html>
  );
}
