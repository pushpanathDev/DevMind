"use client";

import { useLinkStatus } from "next/link";

function LogoMark() {
  const { pending } = useLinkStatus();

  return (
    <svg aria-hidden="true" viewBox="0 0 22 22" fill="none" className={`h-[22px] w-[22px] ${pending ? "animate-pulse" : ""}`}>
      <path d="M4 3h6a8 8 0 0 1 0 16H4" stroke="#eceef2" strokeWidth="2.4" />
    </svg>
  );
}

export function Logo() {
  return (
    <span className="flex items-center gap-2.5 text-[17px] font-bold tracking-[-0.02em]">
      <LogoMark />
      DevMind
    </span>
  );
}
