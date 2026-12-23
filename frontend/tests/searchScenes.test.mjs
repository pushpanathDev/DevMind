// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { alignCode, chooseScene, SCENE_MS } from "../src/lib/searchScenes.ts";

const LINE = { file: "a.py", line: 1, text: "x" };

function step(number, preview = [LINE]) {
  return { number, action: "search", detail: "x", found: "", seconds: 0, preview };
}

function answer(steps, content = "", streaming = true) {
  return { agent_steps: steps, content, streaming };
}

test("before the first step the waiting picture is shown", () => {
  assert.deepEqual(chooseScene(answer([]), -1, 0), { step: -1, stage: -1, open: true, wait: null });
  assert.equal(chooseScene(answer([step(1)]), -1, 0).wait, 0);
});

test("fast steps wait until the scene was shown long enough", () => {
  const fast = answer([step(1), step(2), step(3)]);
  assert.deepEqual(chooseScene(fast, 0, 300), { step: 0, stage: 0, open: true, wait: SCENE_MS - 300 });
  assert.equal(chooseScene(fast, 0, 5000).wait, 0);
  assert.equal(chooseScene(fast, 1, 0).wait, SCENE_MS);
  assert.deepEqual(chooseScene(fast, 2, 0), { step: 2, stage: 2, open: true, wait: null });
});

test("a step with an empty preview keeps the last picture", () => {
  const steps = [step(1), step(2, []), step(3, undefined)];
  steps[2].preview = undefined;
  assert.equal(chooseScene(answer(steps), 1, 0).step, 1);
  assert.equal(chooseScene(answer(steps), 1, 0).stage, 0);
  assert.equal(chooseScene(answer(steps), 2, 0).stage, 0);
  assert.equal(chooseScene(answer([step(1, [])]), 0, 0).stage, -1);
});

test("the first text of the answer drops the waiting scenes", () => {
  const early = answer([step(1), step(2), step(3)], "The");
  assert.deepEqual(chooseScene(early, 0, 100), { step: 0, stage: 0, open: false, wait: null });
});

test("stop drops the waiting scenes", () => {
  const stopped = answer([step(1), step(2)], "", false);
  assert.deepEqual(chooseScene(stopped, 0, 100), { step: 0, stage: 0, open: false, wait: null });
  assert.equal(chooseScene(answer([step(1)], "", false), -1, 0).wait, null);
});

function align(...texts) {
  return alignCode(texts.map((text) => ({ ...LINE, text })));
}

test("code loses the indentation that its lines share", () => {
  assert.deepEqual(align("        if a:", "", "            b"), ["if a:", "", "    b"]);
  assert.deepEqual(align("def f():", "    return 1"), ["def f():", "    return 1"]);
});

test("the first line of a method fits to the lines below it", () => {
  assert.deepEqual(align("def send(", "        self,", "        a,"), ["def send(", "    self,", "    a,"]);
  assert.deepEqual(align("def send(", "        self", "    ):"), ["def send(", "    self", "):"]);
  assert.deepEqual(align("@property", "    def a(self):", "        b"), ["@property", "def a(self):", "    b"]);
});
