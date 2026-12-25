import type { Metadata, Viewport } from "next";
import { JetBrains_Mono, Schibsted_Grotesk } from "next/font/google";
import "./globals.css";
import { AuthGuard } from "@/components/AuthGuard";
import { UserProvider } from "@/hooks/useUser";

const schibstedGrotesk = Schibsted_Grotesk({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "DevMind — Codebase Intelligence",
  description:
    "AST-aware RAG over any GitHub repo. Ask questions, get grounded answers with exact file:line citations.",
};

/** The page gets smaller when the keyboard of a phone opens, so the question field stays visible. */
export const viewport: Viewport = {
  interactiveWidget: "resizes-content",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${schibstedGrotesk.variable} ${jetbrainsMono.variable}`}>
      {/* Browser extensions add attributes to <body> before React starts. */}
      <body className="min-h-screen bg-dm-base text-dm-text-1 font-sans antialiased" suppressHydrationWarning>
        <UserProvider>
          <AuthGuard>{children}</AuthGuard>
        </UserProvider>
      </body>
    </html>
  );
}
