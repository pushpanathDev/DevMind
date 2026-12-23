// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { countdownStep, planRetry, toTurns } from "../src/lib/chatMessages.ts";

function msg(id, role, content = "") {
  return { id, role, content, timestamp: new Date() };
}

function countUsers(messages) {
  let count = 0;
  for (const item of messages) {
    if (item.role === "user") count++;
  }
  return count;
}

function ids(messages) {
  return messages.map((item) => item.id).join(",");
}

test("a failed answer stays under its question", () => {
  const chat = [msg("u1", "user", "one"), msg("a1", "error", "failed"), msg("u2", "user", "two"), msg("a2", "assistant", "ok")];
  const plan = planRetry(chat, "a1", "new");
  assert.equal(ids(plan.messages), "u1,a1,u2,a2");
  assert.equal(plan.question, "one");
  assert.equal(plan.answerId, "a1");
  assert.equal(plan.messages[1].role, "assistant");
  assert.equal(plan.messages[1].content, "");
  assert.equal(plan.messages[1].streaming, true);
});

test("retrying from the question or from a finished answer replaces that answer", () => {
  const chat = [msg("u1", "user", "one"), msg("a1", "assistant", "done"), msg("u2", "user", "two"), msg("a2", "assistant", "ok")];
  assert.equal(ids(planRetry(chat, "u1", "new").messages), "u1,a1,u2,a2");
  assert.equal(planRetry(chat, "a1", "new").question, "one");
  assert.equal(planRetry(chat, "u1", "new").messages[1].content, "");
  assert.equal(planRetry(chat, "u1", "new").messages[3].content, "ok");
});

test("a saved question without an answer gets one right below it", () => {
  const last = [msg("u1", "user", "one"), msg("a1", "assistant", "ok"), msg("u2", "user", "two")];
  const planLast = planRetry(last, "u2", "new");
  assert.equal(ids(planLast.messages), "u1,a1,u2,new");
  assert.equal(planLast.answerId, "new");

  const middle = [msg("u1", "user", "one"), msg("u2", "user", "two"), msg("a2", "assistant", "ok")];
  assert.equal(ids(planRetry(middle, "u1", "new").messages), "u1,new,u2,a2");
});

test("a rate-limit message is replaced in place", () => {
  const chat = [msg("u1", "user", "one"), msg("a1", "rate_limit", "slow down")];
  const plan = planRetry(chat, "a1", "new");
  assert.equal(ids(plan.messages), "u1,a1");
  assert.equal(plan.messages[1].role, "assistant");
});

test("a retry never adds a question and does not change the input", () => {
  const chat = [msg("u1", "user", "one"), msg("u2", "user", "two"), msg("a2", "error", "x")];
  for (const target of ["u1", "u2", "a2"]) {
    const plan = planRetry(chat, target, "new");
    assert.equal(countUsers(plan.messages), 2);
  }
  assert.equal(ids(chat), "u1,u2,a2");
  assert.equal(planRetry(chat, "missing", "new"), null);
});

test("the countdown reaches 0 and stays there", () => {
  const start = { a: 3, b: 1 };
  let waits = start;
  for (let i = 0; i < 5; i++) waits = countdownStep(waits);
  assert.deepEqual(waits, { a: 0, b: 0 });
  assert.deepEqual(start, { a: 3, b: 1 });
  assert.deepEqual(countdownStep({ a: 3 }), { a: 2 });
});

test("messages are grouped into questions with their answers", () => {
  const chat = [msg("u1", "user"), msg("a1", "assistant"), msg("u2", "user"), msg("u3", "user"), msg("a3", "error")];
  const turns = toTurns(chat);
  assert.deepEqual(turns.map((turn) => turn.question.id), ["u1", "u2", "u3"]);
  assert.deepEqual(turns.map((turn) => turn.answer?.id ?? null), ["a1", null, "a3"]);
});
