"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ApiError } from "@/lib/api";
import type { Repo } from "@/lib/types";

export function AddRepoForm({ onAdd }: { onAdd: (url: string) => Promise<Repo> }) {
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [url, setUrl] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    const trimmed = url.trim();
    if (!trimmed) { inputRef.current?.focus(); return; }
    setError(null);
    setSubmitting(true);
    try {
      const repo = await onAdd(trimmed);
      router.push(`/repos/${repo.id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server. It may be waking up, try again in a minute.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-w-0 flex-[0_1_520px] flex-col gap-3">
      {/* noValidate: the server checks the URL and explains what is wrong. */}
      <form
        noValidate
        aria-label="Add a repository"
        onSubmit={handleSubmit}
        className={`flex gap-1.5 rounded-xl border bg-dm-surface p-[5px] ${error ? "border-red-400" : "border-[#2e343f]"}`}
      >
        <label htmlFor="repo-url" className="sr-only">GitHub repository URL</label>
        <input
          id="repo-url"
          ref={inputRef}
          type="url"
          value={url}
          onChange={(e) => { setUrl(e.target.value); setError(null); }}
          readOnly={submitting}
          aria-invalid={error !== null}
          aria-describedby={error ? "repo-url-error" : undefined}
          placeholder="https://github.com/owner/repo"
          className="h-11 min-w-0 flex-1 rounded-lg bg-transparent px-3 font-mono text-base sm:h-[38px] sm:text-sm text-dm-text-1 placeholder:text-dm-text-3"
        />
        <button
          type="submit"
          aria-disabled={submitting}
          className={`min-h-11 flex-shrink-0 rounded-lg sm:min-h-[38px] bg-dm-text-1 px-[18px] font-semibold text-dm-base transition-opacity ${submitting ? "cursor-wait opacity-70" : "hover:opacity-90"}`}
        >
          {submitting ? "Adding…" : "Add repo"}
        </button>
      </form>
      {error && (
        <p id="repo-url-error" role="alert" className="animate-fade-in text-[15px] text-red-400">{error}</p>
      )}
    </div>
  );
}
