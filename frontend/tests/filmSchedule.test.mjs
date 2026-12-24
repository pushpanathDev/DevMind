// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CONNECT, COPY, GROUND, LEARN, READ, SCENE_SECONDS, SPLIT, canPlay, filmParts, latestScene, nextScene,
} from "../src/lib/film/schedule.ts";

const files = [{ p: "a.py", n: 2, L: [[0, 5], [4, 9]] }];
const piece = { f: 0, s: 1, e: 2, n: "run", k: "f" };
const placed = { ...piece, v: [0, 0, 1], o: [0, 1, 0], g: 2 };

const NOTHING = filmParts(null);
const CLONED = filmParts({ files });
const CHUNKED = filmParts({ files, pieces: [piece] });
const EMBEDDED = filmParts({ files, pieces: [placed], net: [] });
const COMPLETE = filmParts({ files, pieces: [placed], net: [], edges: [[0, 0, 1]] });

function next(scene, seconds, parts, status = "indexing", openedLate = false) {
  return nextScene({ scene, seconds, parts, status, openedLate });
}

test("a fast backend: every scene still gets its time, one after another", () => {
  assert.equal(next(GROUND, 0, COMPLETE), COPY);
  for (const scene of [COPY, READ, SPLIT, LEARN]) {
    assert.equal(next(scene, SCENE_SECONDS[scene] - 0.1, COMPLETE), scene);
    assert.equal(next(scene, SCENE_SECONDS[scene], COMPLETE), scene + 1);
  }
  assert.equal(next(CONNECT, 1000, COMPLETE), CONNECT);
});

test("a scene waits until the data of the next one is there", () => {
  assert.equal(next(GROUND, 60, NOTHING), GROUND);
  assert.equal(next(COPY, 60, CLONED), COPY);
  assert.equal(next(COPY, 60, CHUNKED), READ);
});

test("a long embed: the ball stays until the calls are known", () => {
  assert.equal(next(SPLIT, 6, CHUNKED), LEARN);
  assert.equal(next(LEARN, 1.5, CHUNKED), LEARN);
  assert.equal(next(LEARN, 60, EMBEDDED), LEARN);
  assert.equal(next(LEARN, 3, COMPLETE), LEARN);
  assert.equal(next(LEARN, 7, COMPLETE), CONNECT);
});

test("ready early: the film goes on scene by scene", () => {
  assert.equal(next(READ, 2, COMPLETE, "ready"), READ);
  assert.equal(next(READ, 5, COMPLETE, "ready"), SPLIT);
});

test("opened late: the film starts at the latest scene that has its data", () => {
  assert.equal(next(GROUND, 0, CLONED, "indexing", true), COPY);
  assert.equal(next(GROUND, 0, CHUNKED, "indexing", true), LEARN);
  assert.equal(next(GROUND, 0, EMBEDDED, "indexing", true), LEARN);
  assert.equal(next(GROUND, 0, COMPLETE, "indexing", true), CONNECT);
});

test("no data, no files or a queued repo: only the ground", () => {
  assert.equal(next(GROUND, 60, NOTHING, "ready"), GROUND);
  assert.equal(next(GROUND, 60, NOTHING, "ready", true), GROUND);
  assert.equal(next(GROUND, 60, filmParts({ files: [], pieces: [] })), GROUND);
  assert.equal(next(CONNECT, 60, COMPLETE, "pending"), GROUND);
});

test("a repo without calls reaches the last scene", () => {
  const noCalls = filmParts({ files, pieces: [placed], net: [], edges: [] });
  assert.equal(next(LEARN, 7, noCalls), CONNECT);
  assert.equal(latestScene(noCalls), CONNECT);
});

test("a repo without functions stays at the plan, one with very few at the ball", () => {
  const noFunctions = filmParts({ files, pieces: [], edges: [] });
  assert.equal(next(COPY, 60, noFunctions, "ready"), COPY);
  const veryFew = filmParts({ files, pieces: [piece], edges: [] });
  assert.equal(next(LEARN, 60, veryFew, "ready"), LEARN);
  assert.equal(canPlay(CONNECT, veryFew), false);
});
