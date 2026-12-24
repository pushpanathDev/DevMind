"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { CodeSample } from "@/components/CodeSample";
import { Logo } from "@/components/Logo";
import { isAuthenticated } from "@/lib/auth";

function BranchIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="h-[18px] w-[18px]">
      <path d="M5 6v6M5 6a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6ZM5 15.6a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6ZM13 6.5a1.8 1.8 0 1 0 0-3.6 1.8 1.8 0 0 0 0 3.6ZM13 6.5c0 3-3 3.5-8 5.5" />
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
    <div className="grid min-h-screen grid-cols-1 leading-[1.55] lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <main className="flex min-w-0 flex-col gap-12 px-[clamp(20px,3.3vw,48px)] pb-9 pt-[26px]">
        <Logo />

        <div className="flex flex-col gap-5 lg:my-auto">
          <h1 className="text-[clamp(38px,3.6vw,52px)] font-bold leading-[1.04] tracking-[-0.035em]">
            Read code<br />you didn’t write.
          </h1>
          <p className="max-w-[27em] text-[16.5px] text-dm-text-2">
            Add a repo and ask it questions. Every answer shows the file and lines it came from.
          </p>
          {failed && (
            <p role="alert" className="text-base text-red-400">
              Sign-in did not work. Please try again.
            </p>
          )}
          <button
            type="button"
            onClick={continueWithGitHub}
            className="flex min-h-12 items-center gap-2.5 self-start rounded-[10px] bg-dm-text-1 px-[22px] font-semibold text-dm-base transition-colors hover:bg-white"
          >
            <BranchIcon />
            {opening ? "Opening GitHub…" : "Continue with GitHub"}
          </button>
        </div>

        <p className="text-sm text-dm-text-3">Works with public GitHub repositories.</p>
      </main>

      <CodeSample layout="stacked" />
    </div>
  );
}
