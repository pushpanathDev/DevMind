"use client";

import { Header } from "@/components/Header";
import { AddRepoForm } from "@/components/home/AddRepoForm";
import { ExampleAnswer } from "@/components/home/ExampleAnswer";
import { RepoList } from "@/components/home/RepoList";
import { useRepos } from "@/hooks/useRepos";

function HowItWorks() {
  return (
    <section
      aria-labelledby="how"
      className="flex flex-wrap gap-x-[clamp(24px,4vw,64px)] gap-y-5 border-t border-dm-border px-page pb-9 pt-[30px] text-dm-text-2"
    >
      <h2 id="how" className="flex-[1_1_200px] text-[22px] font-bold leading-[1.2] tracking-[-0.02em] text-dm-text-1">
        How it finds the answer
      </h2>
      <p className="flex-[1_1_220px]">
        <b className="text-dm-text-1">Reads by structure.</b> Files are split at functions and classes, so
        each result makes sense on its own.
      </p>
      <p className="flex-[1_1_220px]">
        <b className="text-dm-text-1">Searches twice.</b> By exact words and by meaning, then ranks the
        results together.
      </p>
      <p className="flex-[1_1_220px]">
        <b className="text-dm-text-1">Follows the calls.</b> Agent mode opens callers and definitions in
        other files.
      </p>
    </section>
  );
}

export default function HomePage() {
  const list = useRepos();

  return (
    <div className="flex min-h-screen flex-col leading-[1.55]">
      <Header />
      <div className="flex flex-1 flex-wrap items-stretch">
        <main className="flex min-w-0 flex-[1_1_520px] flex-col gap-[26px] px-page pb-12 pt-[clamp(36px,5.4vw,84px)]">
          <h1 className="text-balance text-[clamp(42px,5.3vw,78px)] font-bold leading-[.98] tracking-[-0.045em]">
            Ask a codebase. See the lines that answer.
          </h1>
          <p className="max-w-[34em] text-lg leading-[1.55] text-dm-text-2">
            Paste a public GitHub repo. DevMind reads the code and answers your questions with the exact
            file and lines behind each claim.
          </p>
          <AddRepoForm onAdd={list.add} />
          <RepoList list={list} />
        </main>
        <ExampleAnswer />
      </div>
      <HowItWorks />
    </div>
  );
}
