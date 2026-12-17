// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { createStreamWatchdog } from "../src/lib/streamWatchdog.ts";

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

test("heartbeats cannot keep a stream alive past the absolute deadline", async () => {
  let reason = null;
  const dog = createStreamWatchdog({
    inactivityMs: 200,
    deadlineMs: 500,
    onTimeout: (r) => (reason = r),
  });
  const started = Date.now();
  while (reason === null && Date.now() - started < 1500) {
    dog.onEvent(); // a "status" heartbeat every 50 ms, like the backend's keepalive
    await sleep(50);
  }
  assert.equal(reason, "deadline");
  assert.ok(Date.now() - started < 800, "deadline fired late");
});

test("silence triggers the inactivity timeout", async () => {
  let reason = null;
  createStreamWatchdog({ inactivityMs: 100, deadlineMs: 1000, onTimeout: (r) => (reason = r) });
  await sleep(250);
  assert.equal(reason, "inactivity");
});

test("stop() cancels both timers", async () => {
  let fired = false;
  const dog = createStreamWatchdog({ inactivityMs: 50, deadlineMs: 80, onTimeout: () => (fired = true) });
  dog.stop();
  await sleep(150);
  assert.equal(fired, false);
});
