import type { Metadata } from "next";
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

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${schibstedGrotesk.variable} ${jetbrainsMono.variable}`}>
      <body className="min-h-screen bg-dm-base text-dm-text-1 font-sans antialiased">
        <UserProvider>
          <AuthGuard>{children}</AuthGuard>
        </UserProvider>
      </body>
    </html>
  );
}
