"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";

const COPIED_MS = 2_000;

interface Props {
  text: string;
  label: string;
  /** Show only the icon; the label is read by screen readers. */
  iconOnly?: boolean;
}

export function CopyButton({ text, label, iconOnly = false }: Props) {
  const [copied, setCopied] = useState(false);
  const Icon = copied ? Check : Copy;

  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), COPIED_MS);
  };

  return (
    <button
      type="button"
      onClick={copy}
      title={iconOnly ? label : undefined}
      className={iconOnly
        ? "inline-flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-[9px] text-dm-code -outline-offset-2 transition-colors hover:bg-dm-elevated lg:h-9 lg:w-9"
        : "min-h-11 transition-colors hover:text-dm-text-1 lg:min-h-8"}
    >
      {iconOnly && <Icon aria-hidden="true" className="h-4 w-4" />}
      <span aria-live="polite" className={iconOnly ? "sr-only" : ""}>{copied ? "Copied" : label}</span>
    </button>
  );
}
