"use client";

import { CodeSample } from "@/components/CodeSample";
import { Header } from "@/components/Header";
import { AddRepoForm } from "@/components/home/AddRepoForm";
import { RepoList } from "@/components/home/RepoList";
import { useRepos } from "@/hooks/useRepos";

/** The same as max_repos_per_user in the backend. */
const MAX_REPOS = 3;

export default function HomePage() {
  const list = useRepos();

  // Repos being deleted no longer count.
  let used = 0;
  for (const repo of list.repos) {
    if (!list.collapsedIds.includes(repo.id)) used++;
  }

  let summary = "";
  if (!list.loading && !list.loadFailed && used === 0) {
    summary = "No repositories yet. Paste a GitHub address to add your first one.";
  } else if (used > 0) {
    summary = `${used} of ${MAX_REPOS} in use.`;
    if (used >= MAX_REPOS) summary += " Delete one to add another.";
  }

  return (
    <div className="flex min-h-screen flex-col leading-[1.55]">
      <Header />
      <main className="flex flex-1 flex-col gap-[26px] px-page pb-8 pt-[22px]">
        <div className="flex flex-wrap items-end justify-between gap-5">
          <div className="min-w-0">
            <h1 className="text-[30px] font-bold leading-[1.2] tracking-[-0.025em]">Your repositories</h1>
            <p className="mt-1 min-h-[1.55em] text-dm-text-2">{summary}</p>
          </div>
          <AddRepoForm onAdd={list.add} />
        </div>
        <RepoList list={list} />
        <CodeSample layout="side" />
      </main>
    </div>
  );
}
