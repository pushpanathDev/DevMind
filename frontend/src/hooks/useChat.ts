import { useEffect, useRef, useState } from "react";
import { ApiError, conversationQueryStream, createConversation, queryStream } from "@/lib/api";
import { countdownStep, emptyAnswer, planRetry } from "@/lib/chatMessages";
import {
  createStreamWatchdog,
  STREAM_DEADLINE_MS,
  STREAM_INACTIVITY_MS,
  streamTimeoutMessage,
} from "@/lib/streamWatchdog";
import type {
  ChatMessage,
  ConversationMode,
  ConversationOut,
  ConversationWithMessages,
  QueryStreamEvent,
} from "@/lib/types";

interface Options {
  repoId: string;
  /** Set when resuming an existing conversation from the sidebar. */
  conversationId?: string;
  /** Saved messages of that conversation. */
  loadedConversation?: ConversationWithMessages;
  /** Called when the first question has created a conversation. */
  onConversationCreated: (conversation: ConversationOut) => void;
  /** Called after a question and its answer are saved. */
  onMessagesSaved: () => void;
}

function toChatMessages(conversation: ConversationWithMessages): ChatMessage[] {
  const saved = conversation.messages;
  return saved.map((m, index) => ({
    id: m.id,
    role: m.role,
    content: m.content,
    citations: m.citations,
    contexts: m.contexts ?? [],
    confidence: m.confidence ?? null,
    confidence_label: m.confidence_label ?? null,
    streaming: false,
    interrupted: m.interrupted ?? false,
    step_count: m.step_count ?? null,
    // A question that no answer follows.
    responseInterrupted:
      m.role === "user" && (!saved[index + 1] || saved[index + 1].role === "user"),
    timestamp: new Date(m.created_at),
  }));
}

/** The message after one stream event. */
function applyEvent(msg: ChatMessage, evt: QueryStreamEvent): ChatMessage {
  switch (evt.type) {
    case "meta":
      return {
        ...msg,
        citations: evt.citations ?? [],
        contexts: evt.contexts ?? [],
        confidence: evt.confidence ?? null,
        confidence_label: evt.confidence_label ?? null,
        rewritten_queries: evt.rewritten_queries ?? [],
      };
    case "meta_update":
      return {
        ...msg,
        confidence: evt.confidence ?? null,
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

export function useChat({
  repoId,
  conversationId,
  loadedConversation,
  onConversationCreated,
  onMessagesSaved,
}: Options) {
  const [messages, setMessages] = useState<ChatMessage[]>(
    () => (loadedConversation ? toChatMessages(loadedConversation) : []),
  );
  const [loading, setLoading] = useState(false);
  /** Seconds left before a retry is allowed, by rate-limit message id. */
  const [rateLimitWaits, setRateLimitWaits] = useState<Record<string, number>>({});
  const conversationIdRef = useRef<string | null>(conversationId ?? null);
  const streamRef = useRef<{ answerId: string; controller: AbortController } | null>(null);

  // Show the loaded conversation when it arrives or changes after mount.
  useEffect(() => {
    if (!loadedConversation) return;
    setMessages(toChatMessages(loadedConversation));
    conversationIdRef.current = loadedConversation.id;
  }, [loadedConversation, conversationId]);

  const counting = Object.values(rateLimitWaits).some((seconds) => seconds > 0);
  useEffect(() => {
    if (!counting) return;
    const timer = setInterval(() => setRateLimitWaits(countdownStep), 1000);
    return () => clearInterval(timer);
  }, [counting]);

  const updateMessage = (id: string, change: (msg: ChatMessage) => ChatMessage) => {
    setMessages((items) => items.map((msg) => (msg.id === id ? change(msg) : msg)));
  };

  // Keeps any partial answer (flagged interrupted); shows `reason` only when nothing arrived.
  const markFailed = (id: string, reason: string) => {
    updateMessage(id, (msg) => ({
      ...msg,
      role: msg.content ? "assistant" : "error",
      content: msg.content || reason,
      streaming: false,
      interrupted: !!msg.content,
    }));
  };

  const showQuestion = (question: string, answerId: string) => {
    const userMessage: ChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: question,
      timestamp: new Date(),
    };
    setMessages((items) => [...items, userMessage, emptyAnswer(answerId)]);
  };

  /** Create the conversation for the first question. */
  const ensureConversation = async (question: string, mode: ConversationMode): Promise<ConversationOut | null> => {
    if (conversationIdRef.current) return null;
    try {
      const conversation = await createConversation(repoId, question.slice(0, 80), mode);
      conversationIdRef.current = conversation.id;
      return conversation;
    } catch {
      // The question is still answered, only not saved.
      return null;
    }
  };

  const streamAnswer = async (question: string, answerId: string, mode: ConversationMode, retry: boolean) => {
    streamRef.current?.controller.abort();
    const controller = new AbortController();
    streamRef.current = { answerId, controller };
    setLoading(true);

    let finished = false;
    const watchdog = createStreamWatchdog({
      inactivityMs: STREAM_INACTIVITY_MS,
      deadlineMs: STREAM_DEADLINE_MS,
      onTimeout: (reason) => {
        console.warn(`[RAG] stream ${reason} timeout — aborting`);
        finished = true;
        markFailed(answerId, streamTimeoutMessage(reason));
        setLoading(false);
        controller.abort();
      },
    });

    const handleEvent = (evt: QueryStreamEvent) => {
      watchdog.onEvent();
      if (evt.type === "status") return;
      if (evt.type === "error") {
        finished = true;
        markFailed(answerId, evt.content ?? "Something went wrong. Please try again.");
        return;
      }
      if (evt.type === "rate_limit") {
        finished = true;
        const seconds = Math.ceil(evt.retry_after ?? 60);
        setRateLimitWaits((waits) => ({ ...waits, [answerId]: seconds }));
      }
      updateMessage(answerId, (msg) => applyEvent(msg, evt));
      if (evt.type === "done") {
        finished = true;
        onMessagesSaved();
      }
    };
    try {
      const created = await ensureConversation(question, mode);
      const savedId = conversationIdRef.current;
      const stream = savedId
        ? conversationQueryStream(repoId, savedId, question, handleEvent, controller.signal, { mode, retry })
        : queryStream(repoId, question, handleEvent, controller.signal, { mode, retry });
      // The request starts before the page switches to the new conversation.
      if (created) onConversationCreated(created);
      await stream;
      if (!finished) {
        console.warn("[RAG] stream ended without done/error event");
        markFailed(answerId, "The connection was lost. Please try again.");
      }
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      console.error("[RAG] stream exception:", err);
      markFailed(answerId, err instanceof ApiError ? err.message : "Could not reach the server. Please try again.");
    } finally {
      watchdog.stop();
      setLoading(false);
    }
  };

  const send = (text: string, mode: ConversationMode) => {
    const question = text.trim();
    if (!question || loading) return;
    const answerId = crypto.randomUUID();
    showQuestion(question, answerId);
    void streamAnswer(question, answerId, mode, false);
  };

  /** Ask a question again. The new answer takes the place of the old one. */
  const retry = (messageId: string, mode: ConversationMode) => {
    if (loading) return;
    const plan = planRetry(messages, messageId, crypto.randomUUID());
    if (!plan || !plan.question.trim()) return;
    setMessages(plan.messages);
    void streamAnswer(plan.question.trim(), plan.answerId, mode, true);
  };

  /** Stop the running answer and keep the text that has arrived. */
  const stop = () => {
    if (!loading || !streamRef.current) return;
    updateMessage(streamRef.current.answerId, (msg) => ({ ...msg, streaming: false, interrupted: true }));
    streamRef.current.controller.abort();
  };

  return { messages, loading, rateLimitWaits, send, retry, stop };
}
