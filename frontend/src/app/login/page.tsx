"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { SearchDemo } from "@/components/login/SearchDemo";
import { Logo } from "@/components/Logo";
import { isAuthenticated } from "@/lib/auth";

function BranchIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2" className="h-5 w-5">
      <circle cx="5" cy="4" r="2.2" />
      <circle cx="5" cy="16" r="2.2" />
      <circle cx="15" cy="7" r="2.2" />
      <path d="M5 6.2v7.6M15 9.2c0 3-4 3-8 4.6" />
    </svg>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const [opening, setOpening] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (isAuthenticated()) router.replace("/");
    setFailed(new URLSearchParams(window.location.search).has("error"));
  }, [router]);

  // The browser's Back button can bring this page back as it was left.
  useEffect(() => {
    const reset = () => setOpening(false);
    window.addEventListener("pageshow", reset);
    return () => window.removeEventListener("pageshow", reset);
  }, []);

  const continueWithGitHub = () => {
    setOpening(true);
    const apiUrl = process.env.NEXT_PUBLIC_BACKEND_URL?.replace(/\/$/, "") || "/api";
    window.location.href = `${apiUrl}/auth/github`;
  };

  return (
    <div className="flex min-h-screen flex-wrap">
      <main className="flex min-w-0 flex-[1_1_420px] flex-col justify-between gap-12 px-[clamp(20px,4vw,60px)] pb-8 pt-[26px]">
        <Logo />

        <div className="flex max-w-[460px] flex-col gap-6">
          <h1 className="text-[clamp(42px,4.9vw,70px)] font-bold leading-[.98] tracking-[-0.045em]">
            Read code you didn’t write.
          </h1>
          <p className="text-lg leading-[1.55] text-dm-text-2">
            Sign in to add a repo and ask it questions. Every answer shows the file and lines it came from.
          </p>
          {failed && (
            <p role="alert" className="text-base text-red-400">
              Sign-in did not work. Please try again.
            </p>
          )}
          <button
            type="button"
            onClick={continueWithGitHub}
            className="flex min-h-14 items-center justify-center gap-3 rounded-[14px] bg-dm-text-1 px-4 text-[17px] font-bold text-dm-base transition-colors hover:bg-white"
          >
            <BranchIcon />
            {opening ? "Opening GitHub…" : "Continue with GitHub"}
          </button>
        </div>

        <p className="text-sm text-dm-text-2">DevMind works with public GitHub repositories.</p>
      </main>

      <SearchDemo />
    </div>
  );
}
