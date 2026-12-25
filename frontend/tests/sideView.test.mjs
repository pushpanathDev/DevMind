// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { getCodeHidden, getCodeShare, getFolderChoices, saveCodeHidden, saveCodeShare, saveFolderChoices } from "../src/lib/savedChoices.ts";
import { buildFileTree } from "../src/lib/fileTree.ts";
import { chooseSideView, firstSource } from "../src/lib/sources.ts";

const CONTEXTS = [
  { file: "src/api.py", start_line: 1, end_line: 90, code: "", sources: [] },
  { file: "src/adapters.py", start_line: 600, end_line: 700, code: "", sources: [] },
];

function answer(content, fields = {}) {
  return { id: "a1", role: "assistant", content, contexts: CONTEXTS, streaming: false, ...fields };
}

function code(answerId, index, lines) {
  return { kind: "code", source: { answerId, index, lines }, contexts: CONTEXTS };
}

const FILES = { kind: "files" };
const FIRST = code("a1", 0, null);
const CITED = code("a1", 1, { start: 681, end: 684 });
/** The code that was open when the question was asked. */
const BEFORE = code("a0", 1, null);

test("a new chat shows the files", () => {
  assert.deepEqual(chooseSideView(null, null, FILES, true), FILES);
});

test("a search keeps what was shown until the text starts", () => {
  const searching = answer("", { streaming: true, contexts: [] });
  assert.deepEqual(chooseSideView(searching, null, FILES, true), FILES);
  assert.deepEqual(chooseSideView(searching, null, BEFORE, true), BEFORE);
  assert.deepEqual(chooseSideView(answer("", { streaming: true }), null, BEFORE, true), BEFORE);
  // "Ask again" empties the answer whose code is open.
  assert.deepEqual(chooseSideView(searching, null, CITED, true), CITED);
});

test("the first source is shown until a citation appears", () => {
  const during = (content) => chooseSideView(answer(content, { streaming: true }), null, BEFORE, true);
  assert.deepEqual(during("The value"), FIRST);
  assert.deepEqual(during("The value [src/adapters.py:681-6"), FIRST);
  assert.deepEqual(during("The value [src/adapters.py:681-684]"), CITED);
  assert.deepEqual(during("The value [src/adapters.py:681-684] and [src/api.py:5-9]"), CITED);
});

test("a citation without a source or inside inline code does not count", () => {
  const text = "[other.py:1-2] `[src/api.py:1-2]` [src/adapters.py:681-684]";
  assert.deepEqual(chooseSideView(answer(text), null, FILES, true), CITED);
});

test("the pick of the reader stays, also while an answer is written", () => {
  const picked = { view: BEFORE, wide: true };
  const files = { view: FILES, wide: true };
  assert.deepEqual(chooseSideView(answer("", { streaming: true }), picked, FILES, true), BEFORE);
  assert.deepEqual(chooseSideView(answer("[src/adapters.py:681-684]", { streaming: true }), picked, FILES, true), BEFORE);
  assert.deepEqual(chooseSideView(answer("[src/adapters.py:681-684]"), files, BEFORE, true), FILES);
});

test("an answer without sources or text changes nothing", () => {
  assert.deepEqual(chooseSideView(answer("Hello", { contexts: [] }), null, BEFORE, true), BEFORE);
  assert.deepEqual(chooseSideView(answer(""), null, BEFORE, true), BEFORE);
  assert.deepEqual(chooseSideView(answer("Failed", { role: "error" }), null, BEFORE, true), BEFORE);
  assert.deepEqual(chooseSideView(answer("Wait", { role: "rate_limit" }), null, FILES, true), FILES);
});

test("a saved chat shows the first citation of its last answer", () => {
  assert.deepEqual(chooseSideView(answer("Saved [src/adapters.py:681-684]."), null, FILES, true), CITED);
  assert.deepEqual(chooseSideView(answer("Saved without a citation."), null, FILES, true), FIRST);
});

test("on a small screen only a pick opens something", () => {
  const cited = answer("[src/adapters.py:681-684]");
  assert.equal(chooseSideView(null, null, FILES, false), null);
  assert.equal(chooseSideView(answer("", { streaming: true }), null, BEFORE, false), null);
  assert.equal(chooseSideView(cited, null, FILES, false), null);
  assert.deepEqual(chooseSideView(cited, { view: FILES, wide: false }, BEFORE, false), FILES);
  // Picked in the wide layout, before the window became smaller.
  assert.equal(chooseSideView(cited, { view: FILES, wide: true }, FILES, false), null);
});

test("the code side is shown until the reader hides it, and the choice is remembered", () => {
  const saved = new Map();
  globalThis.localStorage = { getItem: (key) => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) };
  assert.equal(getCodeHidden(), false);
  saveCodeHidden(true);
  assert.equal(getCodeHidden(), true);
  saveCodeHidden(false);
  assert.equal(getCodeHidden(), false);
});

test("the split is remembered, and a bad value is ignored", () => {
  const saved = new Map();
  globalThis.localStorage = { getItem: (key) => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) };
  assert.equal(getCodeShare(), null);
  saveCodeShare(0.6);
  assert.equal(getCodeShare(), 0.6);
  saveCodeShare(7);
  assert.equal(getCodeShare(), null);
});

test("opened and closed folders are remembered for each repo, and bad values are ignored", () => {
  const saved = new Map();
  globalThis.localStorage = { getItem: (key) => saved.get(key) ?? null, setItem: (key, value) => saved.set(key, value) };
  assert.deepEqual(getFolderChoices("a"), {});
  saveFolderChoices("a", { "src/requests": false, tests: true });
  assert.deepEqual(getFolderChoices("a"), { "src/requests": false, tests: true });
  assert.deepEqual(getFolderChoices("b"), {});
  saved.set("devmind_folders_c", JSON.stringify({ docs: "yes", tests: true }));
  assert.deepEqual(getFolderChoices("c"), { tests: true });
  saved.set("devmind_folders_d", "not json");
  assert.deepEqual(getFolderChoices("d"), {});
});

test("without storage the code side is shown", () => {
  const blocked = () => { throw new Error("blocked"); };
  globalThis.localStorage = { getItem: blocked, setItem: blocked };
  saveCodeHidden(true);
  assert.equal(getCodeHidden(), false);
});

test("without sources there is no first source", () => {
  assert.equal(firstSource(answer("[src/api.py:1-2]", { contexts: [] })), null);
});

test("a citation with one line is found like a range of one line", () => {
  const contexts = [{ file: "src/api.py", start_line: 1, end_line: 9, code: "x", sources: [] }];
  const source = firstSource(answer("See [src/api.py:5].", { contexts }));
  assert.deepEqual(source.lines, { start: 5, end: 5 });
  assert.equal(source.index, 0);
});

function file(path, count) {
  return { path, symbols: [], symbol_count: count };
}

test("the files open at the folder with the most definitions that is not tests, docs or examples", () => {
  const { root, main } = buildFileTree([
    file("docs/conf.py", 40), file("setup.py", 60), file("src/requests/api.py", 8), file("src/requests/auth.py", 9),
    file("src/requests/compat/old.py", 5), file("tests/test_api.py", 90),
  ]);
  assert.equal(main, "src/requests");
  assert.deepEqual(root.folders.map((folder) => folder.name), ["src/requests", "docs", "tests"]);
  assert.deepEqual(root.folders[0].folders.map((folder) => folder.name), ["compat"]);
  assert.deepEqual(root.files.map((item) => item.path), ["setup.py"]);
});

test("without definitions no folder is open", () => {
  assert.equal(buildFileTree([file("guide/a.md", 0), file("tests/a.py", 3)]).main, null);
  assert.equal(buildFileTree([]).main, null);
});
