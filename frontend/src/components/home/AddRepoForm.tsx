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
    <div className="flex flex-col gap-3">
      {/* noValidate: the server checks the URL and explains what is wrong. */}
      <form
        noValidate
        aria-label="Add a repository"
        onSubmit={handleSubmit}
        className={`flex flex-wrap gap-2 rounded-2xl border bg-dm-surface p-2 ${error ? "border-red-400" : "border-[#343a42]"}`}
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
          className="h-[52px] min-w-0 flex-[1_1_260px] rounded-[9px] bg-transparent px-3 font-mono text-base text-dm-text-1 placeholder:text-dm-text-3"
        />
        <button
          type="submit"
          aria-disabled={submitting}
          className={`h-[52px] flex-grow rounded-[10px] bg-dm-text-1 px-6 font-bold text-dm-base transition-opacity sm:flex-grow-0 ${submitting ? "cursor-wait opacity-70" : "hover:opacity-90"}`}
        >
          {submitting ? "Adding the repo…" : "Read this repo"}
        </button>
      </form>
      {error && (
        <p id="repo-url-error" role="alert" className="animate-fade-in text-[15px] text-red-400">{error}</p>
      )}
    </div>
  );
}
