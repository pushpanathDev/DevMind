import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { GlobalShortcuts } from "@/components/GlobalShortcuts";
import { NavKButton } from "@/components/NavKButton";
import { AuthGuard, UserProfile } from "@/components/AuthControls";
import { UserProvider } from "@/hooks/useUser";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  weight: ["400", "500", "600"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "DevMind — Codebase Intelligence",
  description:
    "AST-aware RAG over any GitHub repo. Ask questions, get grounded answers with exact file:line citations.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable}`}>
      <body className="min-h-screen bg-dm-base text-dm-text-1 font-sans antialiased">
        <UserProvider>
        <AuthGuard>

        {/* ── Top nav ────────────────────────────────────────── */}
        <header className="sticky top-0 z-50 border-b border-dm-border bg-dm-base/90 backdrop-blur-xl">
          <div className="mx-auto max-w-6xl px-5 h-12 flex items-center justify-between">

            {/* Logo */}
            <a href="/" className="flex items-center gap-2.5 group">
              {/* Icon mark */}
              <div className="relative h-7 w-7">
                <div className="absolute inset-0 rounded-lg bg-dm-accent" />
                <div className="relative h-full w-full rounded-lg flex items-center justify-center">
                  {/* Simple circuit/brain mark */}
                  <svg viewBox="0 0 20 20" className="h-4 w-4 text-white" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="10" cy="10" r="3" />
                    <path d="M10 3v2M10 15v2M3 10h2M15 10h2M5.5 5.5l1.5 1.5M13 13l1.5 1.5M5.5 14.5l1.5-1.5M13 7l1.5-1.5" />
                  </svg>
                </div>
              </div>
              <span className="text-[14px] font-bold tracking-tight text-dm-text-1 group-hover:text-white transition-colors">
                Dev<span className="text-dm-accent">Mind</span>
              </span>
            </a>

            {/* Right actions */}
            <div className="flex items-center gap-1">
              <a
                href={`${process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000"}/docs`}
                target="_blank"
                className="rounded-md px-2.5 py-1 text-[12px] text-dm-text-3 hover:text-dm-text-2 hover:bg-dm-elevated transition-colors"
              >
                API docs
              </a>
              <NavKButton />
              <UserProfile />
            </div>
          </div>
        </header>

        <div>{children}</div>

        <GlobalShortcuts />
        </AuthGuard>
        </UserProvider>
      </body>
    </html>
  );
}
