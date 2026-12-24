"use client";

import { useLinkStatus } from "next/link";
import { Loader2 } from "lucide-react";

/** Shows inside a Link while its page is on the way. Keeps its place when hidden. */
export function PendingLink({ label }: { label?: string }) {
  const { pending } = useLinkStatus();

  return (
    <span role="status" className={`flex flex-shrink-0 items-center gap-1.5 text-sm text-dm-text-2 ${pending ? "" : "invisible"}`}>
      <Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />
      {label}
    </span>
  );
}
