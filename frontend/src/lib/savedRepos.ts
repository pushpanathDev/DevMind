import type { Repo } from "./types";

/** The repos last received, so a page can show them without waiting. */
let saved: Repo[] | null = null;

export function getSavedRepos() {
  return saved;
}

export function getReadyRepo(id: string) {
  for (const repo of saved ?? []) {
    if (repo.id === id && repo.status === "ready") return repo;
  }
  return null;
}

/** Null forgets them. */
export function saveRepos(repos: Repo[] | null) {
  saved = repos;
}
