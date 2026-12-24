// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  CONNECT, COPY, GROUND, LEARN, READ, SCENE_SECONDS, SPLIT, canPlay, filmParts, latestScene, nextScene, stepState,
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

/** The states of the five steps, one letter each: waiting, current or done. */
function steps({ scene = GROUND, over = false, last = false, replay = false, ...rest } = {}) {
  const view = { scene, over, last, replay };
  const moment = { view, ready: false, pending: false, activeStep: null, noFilm: false, ...rest };
  let letters = "";
  for (let index = 0; index < 5; index++) letters += stepState(index, moment)[0];
  return letters;
}

test("steps: all waiting while queued or before the first event", () => {
  assert.equal(steps({ pending: true, activeStep: 0 }), "wwwww");
  assert.equal(steps(), "wwwww");
});

test("steps: the one of the scene is current until the scene has had its time", () => {
  assert.equal(steps({ activeStep: 0 }), "cwwww");
  assert.equal(steps({ scene: COPY }), "cwwww");
  assert.equal(steps({ scene: SPLIT }), "ddcww");
});

test("steps: after its time the next one is current, with or without its data", () => {
  assert.equal(steps({ scene: COPY, over: true, last: true }), "dcwww");
  assert.equal(steps({ scene: COPY, over: true }), "dcwww");
});

test("steps: all done once the film has reached its end", () => {
  assert.equal(steps({ scene: CONNECT, last: true, ready: true }), "ddddc");
  assert.equal(steps({ scene: CONNECT, over: true, last: true, ready: true }), "ddddd");
  assert.equal(steps({ scene: CONNECT, over: true, last: true }), "ddddd");
  assert.equal(steps({ scene: COPY, over: true, last: true, ready: true }), "ddddd");
});

test("steps: a repo that is ready early follows the film", () => {
  assert.equal(steps({ scene: READ, ready: true }), "dcwww");
  assert.equal(steps({ scene: READ, over: true, ready: true }), "ddcww");
  assert.equal(steps({ ready: true }), "ddddd");
});

test("steps: a replayed scene is the current step", () => {
  assert.equal(steps({ scene: READ, replay: true, ready: true }), "dcddd");
  assert.equal(steps({ scene: CONNECT, over: true, last: true, replay: true, ready: true }), "ddddc");
});

test("steps: without film data they follow the backend", () => {
  assert.equal(steps({ activeStep: 2, noFilm: true }), "ddcww");
  assert.equal(steps({ activeStep: 5, noFilm: true }), "ddddd");
  assert.equal(steps({ ready: true, noFilm: true }), "ddddd");
});
