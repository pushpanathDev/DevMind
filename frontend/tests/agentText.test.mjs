// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { countSteps, fallbackText, hasPreview, isAgentLimit, resultText, stepName, stepTarget } from "../src/lib/agentText.ts";

function result(stopped, fallback) {
  return { stopped, fallback, steps: 3, seconds: 7.1 };
}

test("every tool has a plain name", () => {
  assert.equal(stepName("search"), "Search");
  assert.equal(stepName("find_symbol"), "Open");
  assert.equal(stepName("callers_of"), "Callers");
  assert.equal(stepName("callees_of"), "Calls");
  assert.equal(stepName("read_lines"), "Read");
  assert.equal(stepName("new_tool"), "new_tool");
});

test("steps are counted in words", () => {
  assert.equal(countSteps(1), "1 step");
  assert.equal(countSteps(7), "7 steps");
});

function step(action, detail, found, count) {
  return { number: 1, action, detail, found, seconds: 0, preview: Array(count).fill({ file: "src/a.py", line: 1, text: "x" }) };
}

test("the result of a step is short", () => {
  assert.equal(resultText(step("search", "timeout", "9 exact matches", 5)), "5 files");
  assert.equal(resultText(step("search", "timeout", "90 exact matches", 7)), "7 or more files");
  assert.equal(resultText(step("search", "how it waits", "0 exact matches", 1)), "Similar code in 1 file");
  assert.equal(resultText(step("search", "timeout", "Already checked", 0)), "Already checked");
  assert.equal(resultText(step("find_symbol", "send", "src/a.py:1-9", 7)), "a.py");
  assert.equal(resultText(step("find_symbol", "send", "send was not found in the index.", 0)), "Not found");
  assert.equal(resultText(step("callers_of", "send", "src/a.py:1", 2)), "2 callers");
  assert.equal(resultText(step("callees_of", "send", "x  src/a.py:1", 1)), "1 call");
  assert.equal(resultText(step("read_lines", "src/a.py:1-200", "src/a.py:1-80", 7)), "Lines 1 to 80");
});

function withScene(files, found = "9 exact matches") {
  return { ...step("search", "timeout", found, 7), scene: { files, pieces: [] } };
}

function lines(count) {
  return Array.from({ length: count }, (_, index) => index + 1);
}

test("an exact search says how many matches in how many files", () => {
  assert.equal(resultText(withScene([{ file: "a.py", lines: lines(12) }, { file: "b.py", lines: [3] }])), "13 matches in 2 files");
  assert.equal(resultText(withScene([{ file: "a.py", lines: [4] }])), "1 match in 1 file");
  assert.equal(resultText(withScene([{ file: "a.py", lines: [4, 5] }])), "2 matches in 1 file");
});

test("a full scene says or more", () => {
  assert.equal(resultText(withScene([{ file: "a.py", lines: lines(60) }])), "60 or more matches in 1 file");
  const many = Array.from({ length: 40 }, (_, index) => ({ file: `f${index}.py`, lines: [1, 2] }));
  assert.equal(resultText(withScene(many)), "80 or more matches in 40 or more files");
});

test("without a scene, or with similar code only, the text stays", () => {
  assert.equal(resultText(step("search", "timeout", "90 exact matches", 7)), "7 or more files");
  assert.equal(resultText(withScene([], "0 exact matches")), "Similar code in 7 or more files");
});

test("a step without a preview cannot be opened", () => {
  assert.equal(hasPreview(step("search", "timeout", "9 exact matches", 5)), true);
  assert.equal(hasPreview(step("callers_of", "send", "", 0)), false);
  assert.equal(hasPreview({ ...step("search", "timeout", "", 0), preview: undefined }), false);
});

test("only a read step loses the folders of its target", () => {
  assert.equal(stepTarget(step("read_lines", "src/a.py:1-9", "", 1)), "a.py:1-9");
  assert.equal(stepTarget(step("search", "/repos/", "", 1)), "/repos/");
});

test("a fallback says why the agent did not change the sources", () => {
  assert.match(fallbackText(result("busy", true)), /^Another agent question was running/);
  assert.match(fallbackText(result("rate_limited", true)), /^The agent had to stop early/);
  assert.match(fallbackText(result("model_error", true)), /^The agent had to stop early/);
  assert.match(fallbackText(result("done", true)), /^The agent checked the code/);
  assert.equal(fallbackText(result("rate_limited", false)), null);
});

test("only the agent limits offer Quick mode", () => {
  assert.equal(isAgentLimit("Daily agent limit reached (5). Normal mode still works."), true);
  assert.equal(isAgentLimit("The demo has reached its daily limit for agent mode. Normal mode still works."), true);
  assert.equal(isAgentLimit("Daily question limit reached (30). Please try again tomorrow."), false);
});
