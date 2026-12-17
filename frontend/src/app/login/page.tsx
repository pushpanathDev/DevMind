"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Github } from "lucide-react";
import { isAuthenticated } from "@/lib/auth";

export default function LoginPage() {
  const router = useRouter();

  useEffect(() => {
    if (isAuthenticated()) router.replace("/");
  }, [router]);

  const continueWithGitHub = () => {
    const apiUrl = process.env.NEXT_PUBLIC_BACKEND_URL?.replace(/\/$/, "") || "/api";
    window.location.href = `${apiUrl}/auth/github`;
  };

  return (
    <main className="dot-grid flex min-h-[calc(100vh-3rem)] items-center justify-center px-5 py-12">
      <section className="w-full max-w-sm rounded-2xl border border-dm-border bg-dm-surface/95 p-8 text-center shadow-card">
        <div className="relative mx-auto mb-4 h-10 w-10">
          <div className="absolute inset-0 rounded-xl bg-dm-accent" />
          <div className="relative flex h-full w-full items-center justify-center rounded-xl text-lg font-bold text-white">
            D
          </div>
        </div>
        <h1 className="text-xl font-semibold tracking-tight text-dm-text-1">
          Dev<span className="text-dm-accent">Mind</span>
        </h1>
        <p className="mt-2 text-[13px] leading-relaxed text-dm-text-3">
          Sign in to explore and understand your codebases.
        </p>
        <button
          type="button"
          onClick={continueWithGitHub}
          className="mt-7 inline-flex w-full items-center justify-center gap-2.5 rounded-lg bg-dm-accent px-4 py-3 text-[13px] font-semibold text-white transition-colors hover:bg-dm-accent-hover"
        >
          <Github className="h-4 w-4" />
          Continue with GitHub
        </button>
      </section>
    </main>
  );
}
