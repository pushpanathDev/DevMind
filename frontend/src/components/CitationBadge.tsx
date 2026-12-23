"use client";

import type { Citation } from "@/lib/types";

interface Props {
  citation: Citation;
  index: number;
  onClick?: () => void;
  active?: boolean;
}

export function CitationBadge({ citation, index, onClick, active }: Props) {
  const fileName = citation.file.split("/").pop() ?? citation.file;

  return (
    <button
      onClick={onClick}
      title={`${citation.file}:${citation.start_line}–${citation.end_line}`}
      className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] font-mono transition-colors ${
        active
          ? "bg-dm-accent-subtle text-dm-accent border border-dm-accent/30"
          : "bg-dm-elevated border border-dm-border text-dm-text-3 hover:border-dm-border-strong hover:text-dm-text-2"
      }`}
    >
      <span className={`flex h-3.5 w-3.5 items-center justify-center rounded-sm text-[8px] font-bold ${
        active ? "bg-dm-accent text-dm-base" : "bg-dm-border-strong text-dm-text-1"
      }`}>
        {index}
      </span>
      <span className="truncate max-w-[100px]">{fileName}</span>
      <span className="text-dm-text-3">:{citation.start_line}</span>
    </button>
  );
}
