// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { alignCode } from "../src/lib/codeColors.ts";
import { BUSY_MS, chooseScene, SCENE_MS } from "../src/lib/searchScenes.ts";

const LINE = { file: "a.py", line: 1, text: "x" };
const PIECE = { file: "a.py", start: 1, end: 2, name: "run", line: null, code: [[1, "x"]] };
const CHUNK = { file: "a.py", start_line: 1, end_line: 2, code: "x", sources: [] };

function step(number, action = "search", scene = { files: [], pieces: [PIECE] }) {
  return { number, action, detail: "x", found: "", seconds: 0, preview: [LINE], scene };
}

function answer(steps, content = "", streaming = true, contexts = []) {
  return { agent_steps: steps, content, streaming, contexts };
}

test("Quick: the light waits for the sources, then their files are shown until the text comes", () => {
  assert.deepEqual(chooseScene(answer([]), -1, 0), { step: -1, picture: "wait", open: true, nextInMs: null, busy: false });
  const found = chooseScene(answer([], "", true, [CHUNK]), -1, 5000);
  assert.deepEqual(found, { step: -1, picture: "used", open: true, nextInMs: null, busy: false });
  assert.equal(chooseScene(answer([], "The", true, [CHUNK]), -1, 0).open, false);
});

test("slow agent: the first step comes at once, and each step stays until the next one is there", () => {
  assert.equal(chooseScene(answer([step(1)]), -1, 0).nextInMs, 0);
  const slow = answer([step(1)]);
  assert.deepEqual(chooseScene(slow, 0, 60_000), { step: 0, picture: "search", open: true, nextInMs: null, busy: false });
  assert.equal(chooseScene(answer([step(1), step(2)]), 0, 60_000).nextInMs, 0);
  // The sources arrive after the last step. They do not replace its picture.
  assert.equal(chooseScene(answer([step(1)], "", true, [CHUNK]), 0, 0).picture, "search");
});

test("a step stays 1.9 s when one other waits, and 1.1 s when more wait", () => {
  const two = answer([step(1), step(2)]);
  assert.equal(chooseScene(two, 0, 300).nextInMs, SCENE_MS - 300);
  assert.equal(chooseScene(two, 0, 300).busy, false);
  const three = answer([step(1), step(2), step(3)]);
  assert.equal(chooseScene(three, 0, 300).nextInMs, BUSY_MS - 300);
  assert.equal(chooseScene(three, 0, 300).busy, true);
  assert.equal(chooseScene(three, 0, 1500).nextInMs, 0);
  assert.equal(chooseScene(three, 1, 0).nextInMs, SCENE_MS);
  assert.equal(chooseScene(three, 2, 0).nextInMs, null);
});

test("each kind of step has its picture", () => {
  const steps = [
    step(1, "search"), step(2, "find_symbol"), step(3, "callers_of"), step(4, "callees_of"), step(5, "read_lines"), step(6, "new_tool"),
  ];
  const pictures = steps.map((_, index) => chooseScene(answer(steps), index, 0).picture);
  assert.deepEqual(pictures, ["search", "open", "links", "links", "read", "open"]);
});

test("a step that found nothing keeps the picture calm", () => {
  const empty = { ...step(1, "find_symbol", { files: [], pieces: [] }), preview: [] };
  assert.equal(chooseScene(answer([empty]), 0, 0).picture, "nothing");
  assert.equal(chooseScene(answer([{ ...empty, scene: undefined }]), 0, 0).picture, "nothing");
  // Without a scene the preview counts.
  assert.equal(chooseScene(answer([{ ...step(1), scene: undefined }]), 0, 0).picture, "search");
});

test("the first text closes the block in the middle of a step, and no other step follows", () => {
  const early = answer([step(1), step(2), step(3)], "The");
  assert.deepEqual(chooseScene(early, 0, 100), { step: 0, picture: "search", open: false, nextInMs: null, busy: false });
});

test("stop closes the block, before the first step and between two steps", () => {
  const stopped = answer([step(1), step(2)], "", false);
  assert.deepEqual(chooseScene(stopped, 0, 100), { step: 0, picture: "search", open: false, nextInMs: null, busy: false });
  assert.deepEqual(chooseScene(answer([], "", false), -1, 0), { step: -1, picture: "wait", open: false, nextInMs: null, busy: false });
});
function align(...texts) {
  return alignCode(texts);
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
