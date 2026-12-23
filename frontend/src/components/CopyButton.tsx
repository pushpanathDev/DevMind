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
      className="inline-flex min-h-11 min-w-11 flex-shrink-0 items-center justify-center gap-2 text-sm text-dm-text-2 transition-colors hover:text-dm-text-1"
    >
      <Icon aria-hidden="true" className="h-4 w-4" />
      <span aria-live="polite" className={iconOnly ? "sr-only" : ""}>{copied ? "Copied" : label}</span>
    </button>
  );
}
