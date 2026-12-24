// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { chooseNames, starterTabs } from "../src/lib/starterQuestions.ts";

function file(path, symbols, count = symbols.length) {
  return { path, symbols, symbol_count: count };
}

const MAIN = "src/requests";

test("a normal repo: the file with a class and the most definitions, and names from two files", () => {
  const files = [
    file("src/requests/__init__.py", ["Big"], 99),
    file("src/requests/api.py", ["request", "get"], 30),
    file("src/requests/models.py", ["Request", "Response"], 20),
    file("src/requests/sessions.py", ["Session"], 12),
    file("tests/test_api.py", ["TestApi"], 200),
  ];
  assert.deepEqual(chooseNames(files, MAIN), { file: "models.py", name: "request", other: "Request" });
});

test("without classes the file with the most definitions is used", () => {
  const files = [file("src/requests/a.py", ["one"], 3), file("src/requests/b.py", ["two", "three"], 8)];
  assert.deepEqual(chooseNames(files, MAIN), { file: "b.py", name: "two", other: "one" });
});

test("private names are skipped, and so are __init__ files", () => {
  const files = [
    file("src/requests/a.py", ["_hidden", "shown"], 9),
    file("src/requests/b.py", ["__main__", "Other"], 5),
    file("src/requests/__init__.py", ["Init"], 50),
  ];
  assert.deepEqual(chooseNames(files, MAIN), { file: "b.py", name: "shown", other: "Other" });
});

test("only private names, one file with names, no folder or an empty list give no names", () => {
  assert.equal(chooseNames([file("src/requests/a.py", ["_a", "_b"]), file("src/requests/b.py", ["_c"])], MAIN), null);
  assert.equal(chooseNames([file("src/requests/a.py", ["one", "two"])], MAIN), null);
  assert.equal(chooseNames([file("src/requests/a.py", ["one"])], null), null);
  assert.equal(chooseNames([], MAIN), null);
});

test("the tabs have three questions each, and the names are marked as code", () => {
  const tabs = starterTabs({ file: "sessions.py", name: "Session", other: "send" });
  assert.deepEqual(tabs.map((tab) => tab.label), ["Understand", "Trace", "Who calls it", "What can go wrong"]);
  assert.deepEqual(tabs.map((tab) => tab.questions.length), [3, 3, 3, 3]);
  const question = tabs[0].questions[1];
  assert.equal(question.text, "What is sessions.py for?");
  assert.deepEqual(question.parts, [
    { text: "What is ", code: false },
    { text: "sessions.py", code: true },
    { text: " for?", code: false },
  ]);
});

test("without names only the questions that need none are kept", () => {
  const tabs = starterTabs(null);
  assert.deepEqual(tabs.map((tab) => tab.label), ["Understand", "Trace", "What can go wrong"]);
  assert.deepEqual(tabs.map((tab) => tab.questions.length), [2, 1, 2]);
});

test("main parts give the names: the first, the first from another file, and the file of the first", () => {
  const files = [file("src/requests/a.py", ["one"]), file("src/requests/b.py", ["two"])];
  const parts = [
    { file: "src/requests/sessions.py", symbol: "Session.send" },
    { file: "src/requests/sessions.py", symbol: "Session.request" },
    { file: "src/requests/adapters.py", symbol: "HTTPAdapter.send" },
  ];
  const expected = { file: "sessions.py", name: "Session.send", other: "HTTPAdapter.send" };
  assert.deepEqual(chooseNames(files, MAIN, parts), expected);
  assert.deepEqual(chooseNames([], null, parts), expected);
});

test("without main parts, or with all of them in one file, the names come from the files", () => {
  const files = [file("src/requests/a.py", ["one"], 3), file("src/requests/b.py", ["two"], 8)];
  const today = { file: "b.py", name: "two", other: "one" };
  assert.deepEqual(chooseNames(files, MAIN, []), today);
  assert.deepEqual(chooseNames(files, MAIN, [{ file: "x.py", symbol: "run" }, { file: "x.py", symbol: "stop" }]), today);
  assert.equal(chooseNames([], null, []), null);
});
