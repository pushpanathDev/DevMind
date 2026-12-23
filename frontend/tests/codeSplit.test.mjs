// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { codeLimits, DEFAULT_SHARE, dragSplit, effectiveShare, keySplit } from "../src/lib/codeSplit.ts";

const WIDTH = 1008;
const ROOM = WIDTH - 8;

test("the limits keep 420px for the conversation and 380px for the code", () => {
  const { min, max } = codeLimits(WIDTH);
  assert.equal(Math.round(min * ROOM), 380);
  assert.equal(Math.round(max * ROOM), 580);
});

test("a window that is too narrow for both limits keeps 46/54", () => {
  const narrow = 790;
  assert.deepEqual(codeLimits(narrow), { min: DEFAULT_SHARE, max: DEFAULT_SHARE });
  assert.equal(effectiveShare(narrow, 0.7, true), DEFAULT_SHARE);
  assert.deepEqual(dragSplit(narrow, 100), { share: DEFAULT_SHARE, hide: false });
});

test("a drag stays within the limits and hides past the code limit by 120px", () => {
  assert.equal(Math.round(dragSplit(WIDTH, 500).share * ROOM), 500);
  assert.equal(Math.round(dragSplit(WIDTH, 700).share * ROOM), 580);
  assert.deepEqual(dragSplit(WIDTH, 300).hide, false);
  assert.equal(Math.round(dragSplit(WIDTH, 300).share * ROOM), 380);
  assert.equal(dragSplit(WIDTH, 261).hide, false);
  assert.equal(dragSplit(WIDTH, 259).hide, true);
});

test("a stored share fits a new window, and bigger takes the largest share", () => {
  assert.equal(effectiveShare(WIDTH, 0.54, false), 0.54);
  assert.equal(Math.round(effectiveShare(1000, 0.2, false) * 992), 380);
  assert.equal(Math.round(effectiveShare(WIDTH, 0.54, true) * ROOM), 580);
});

test("keys move the gap by 2 % and stop at the limits", () => {
  assert.equal(keySplit(WIDTH, 0.5, "ArrowLeft"), 0.52);
  assert.equal(keySplit(WIDTH, 0.5, "ArrowRight"), 0.48);
  assert.equal(keySplit(WIDTH, 0.4, "ArrowRight"), codeLimits(WIDTH).min);
  assert.equal(keySplit(WIDTH, 0.57, "ArrowLeft"), codeLimits(WIDTH).max);
  assert.equal(keySplit(WIDTH, 0.5, "Home"), codeLimits(WIDTH).max);
  assert.equal(keySplit(WIDTH, 0.5, "End"), codeLimits(WIDTH).min);
  assert.equal(keySplit(WIDTH, 0.5, "Enter"), DEFAULT_SHARE);
  assert.equal(keySplit(WIDTH, 0.5, "a"), null);
});
