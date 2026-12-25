import Link from "next/link";
import { PathText } from "@/components/PathText";
import type { Repo } from "@/lib/types";

interface Props {
  repo: Repo;
  reindexing: boolean;
  /** Why the last re-index could not start. */
  reindexError: string | null;
  onReindex: () => void;
}

export function FailedScreen({ repo, reindexing, reindexError, onReindex }: Props) {
  return (
    <main className="flex flex-1 flex-col gap-11 px-page pb-11 pt-[clamp(24px,4vw,60px)]">
      <h1 className="break-words text-[clamp(40px,5.8vw,84px)] font-bold leading-[.98] tracking-[-0.045em]">
        Could not read <PathText text={repo.name} />
      </h1>

      <div className="flex flex-col gap-2 border-y border-[#22272d] px-[18px] py-[17px]">
        <h2 className="text-[22px] font-semibold tracking-[-0.02em]">What went wrong</h2>
        <p className="whitespace-pre-wrap break-words text-red-400">
          {repo.error || "The server gave no reason."}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-x-6 gap-y-3.5">
        <button
          type="button"
          onClick={onReindex}
          disabled={reindexing}
          className="min-h-12 rounded-xl bg-dm-text-1 px-[22px] font-bold text-dm-base transition-opacity hover:opacity-90 disabled:opacity-70"
        >
          {reindexing ? "Starting…" : "Re-index"}
        </button>
        <Link href="/" className="flex min-h-12 items-center font-semibold transition-colors hover:text-dm-text-2">
          Back to your repositories
        </Link>
        {reindexError && <p role="alert" className="basis-full text-red-400">{reindexError}</p>}
      </div>
    </main>
  );
}
