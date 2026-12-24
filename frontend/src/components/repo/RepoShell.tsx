import { Loader2 } from "lucide-react";
import { Header } from "@/components/Header";

/** A page with the header and the glow, for a repo that cannot be opened yet. */
export function RepoShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-glow-reading leading-[1.55]">
      <Header />
      {children}
    </div>
  );
}

export function OpeningRepo() {
  return (
    <RepoShell>
      <main className="flex flex-1 items-center justify-center gap-3 px-page pb-11 text-dm-text-2">
        <Loader2 aria-hidden="true" className="h-5 w-5 animate-spin" />
        <p role="status">Opening the repo…</p>
      </main>
    </RepoShell>
  );
}
