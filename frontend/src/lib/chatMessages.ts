import type { ChatMessage } from "./types";

/** An answer that is waiting for its first token. */
export function emptyAnswer(id: string): ChatMessage {
  return {
    id,
    role: "assistant",
    content: "",
    citations: [],
    contexts: [],
    confidence: null,
    rewritten_queries: [],
    agent_steps: [],
    streaming: true,
    interrupted: false,
    timestamp: new Date(),
  };
}

/** A question and its answer. The answer is null when none was saved. */
export interface Turn {
  question: ChatMessage;
  answer: ChatMessage | null;
}

export function toTurns(messages: ChatMessage[]): Turn[] {
  const turns: Turn[] = [];
  for (const msg of messages) {
    if (msg.role === "user") turns.push({ question: msg, answer: null });
    else if (turns.length > 0) turns[turns.length - 1].answer = msg;
  }
  return turns;
}

export interface RetryPlan {
  /** The messages with a new empty answer directly under the question. */
  messages: ChatMessage[];
  question: string;
  answerId: string;
}

/**
 * Plan a retry from any message: the question, or the answer under it.
 * The answer under the question is replaced in place. A question without an
 * answer gets a new one right below it. No question is ever added.
 */
export function planRetry(
  messages: ChatMessage[],
  messageId: string,
  newAnswerId: string,
): RetryPlan | null {
  let questionIndex = messages.findIndex((msg) => msg.id === messageId);
  while (questionIndex >= 0 && messages[questionIndex].role !== "user") {
    questionIndex--;
  }
  if (questionIndex < 0) return null;

  const next = messages[questionIndex + 1];
  const hasAnswer = next !== undefined && next.role !== "user";
  const answerId = hasAnswer ? next.id : newAnswerId;

  const planned = messages.slice();
  planned.splice(questionIndex + 1, hasAnswer ? 1 : 0, emptyAnswer(answerId));
  return { messages: planned, question: messages[questionIndex].content, answerId };
}

/** Take one second off every countdown. It stops at 0. */
export function countdownStep(waits: Record<string, number>): Record<string, number> {
  const next: Record<string, number> = {};
  for (const [id, seconds] of Object.entries(waits)) {
    next[id] = Math.max(0, seconds - 1);
  }
  return next;
}
