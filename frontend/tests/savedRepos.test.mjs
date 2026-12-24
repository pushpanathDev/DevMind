// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { getReadyRepo, getSavedRepos, saveRepos } from "../src/lib/savedRepos.ts";

const REPOS = [
  { id: "a", status: "ready" },
  { id: "b", status: "indexing" },
];

test("a ready repo is given", () => {
  saveRepos(REPOS);
  assert.equal(getReadyRepo("a"), REPOS[0]);
});

test("a repo that is not ready is not given", () => {
  saveRepos(REPOS);
  assert.equal(getReadyRepo("b"), null);
});

test("an unknown id gives nothing", () => {
  saveRepos(REPOS);
  assert.equal(getReadyRepo("c"), null);
});

test("nothing is left after forgetting", () => {
  saveRepos(REPOS);
  saveRepos(null);
  assert.equal(getSavedRepos(), null);
  assert.equal(getReadyRepo("a"), null);
});
