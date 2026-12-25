import type { ChatMessage, ConversationWithMessages, QueryStreamEvent } from "./types";

/** An answer that is waiting for its first token. */
export function emptyAnswer(id: string): ChatMessage {
  return {
    id,
    role: "assistant",
    content: "",
    contexts: [],
    rewritten_queries: [],
    agent_steps: [],
    streaming: true,
    interrupted: false,
    timestamp: new Date(),
  };
}

/** The saved messages of a conversation as the page shows them. */
export function toChatMessages(conversation: ConversationWithMessages): ChatMessage[] {
  return conversation.messages.map((m) => ({
    id: m.id,
    role: m.role,
    content: m.content,
    contexts: m.contexts ?? [],
    confidence_label: m.confidence_label ?? null,
    streaming: false,
    interrupted: m.interrupted ?? false,
    step_count: m.step_count ?? null,
    timestamp: new Date(m.created_at),
  }));
}

/** The message after one stream event. */
export function applyEvent(msg: ChatMessage, evt: QueryStreamEvent): ChatMessage {
  switch (evt.type) {
    case "meta":
      return {
        ...msg,
        contexts: evt.contexts ?? [],
        confidence_label: evt.confidence_label ?? null,
        rewritten_queries: evt.rewritten_queries ?? [],
      };
    case "meta_update":
      return {
        ...msg,
        confidence_label: evt.confidence_label ?? null,
      };
    case "agent_step": {
      const step = {
        number: evt.number ?? 0,
        action: evt.action ?? "",
        detail: evt.detail ?? "",
        found: evt.found ?? "",
        seconds: evt.seconds ?? 0,
        preview: evt.preview,
        scene: evt.scene,
      };
      return { ...msg, agent_steps: [...(msg.agent_steps ?? []), step] };
    }
    case "agent_done":
      return {
        ...msg,
        agent_result: {
          stopped: evt.stopped ?? "",
          steps: evt.steps ?? 0,
          seconds: evt.seconds ?? 0,
          fallback: evt.fallback ?? false,
        },
      };
    case "token":
      return { ...msg, content: msg.content + (evt.text ?? "") };
    case "replace":
      // Same answer with model citation markers turned into [file:start-end].
      return { ...msg, content: evt.text ?? msg.content, replaced: true };
    case "rate_limit":
      return {
        ...msg,
        role: "rate_limit",
        content: evt.content ?? "Rate limited",
        retry_after: evt.retry_after ?? 60,
        streaming: false,
      };
    case "done":
      return { ...msg, streaming: false };
    default:
      return msg;
  }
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
