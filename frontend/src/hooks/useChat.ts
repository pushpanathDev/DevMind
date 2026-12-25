import { useEffect, useRef, useState } from "react";
import { ApiError, createConversation, streamAnswer } from "@/lib/api";
import { applyEvent, countdownStep, emptyAnswer, planRetry, toChatMessages } from "@/lib/chatMessages";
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
  /** Saved messages of that conversation. Only the first value counts: another conversation gets a new Chat. */
  loadedConversation?: ConversationWithMessages;
  /** Called when the first question has created a conversation. */
  onConversationCreated: (conversation: ConversationOut) => void;
  /** Called after a question and its answer are saved. */
  onMessagesSaved: () => void;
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
  // False once this chat has left the page. Its answer keeps running.
  const onPageRef = useRef(false);
  useEffect(() => {
    onPageRef.current = true;
    return () => { onPageRef.current = false; };
  }, []);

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

  const runAnswer = async (question: string, answerId: string, mode: ConversationMode, retry: boolean) => {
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
      const stream = streamAnswer(
        repoId, conversationIdRef.current, question, mode, retry, handleEvent, controller.signal,
      );
      // The request starts before the page switches to the new conversation.
      // If another chat is on the page by now, only the list is refreshed.
      if (created) {
        if (onPageRef.current) onConversationCreated(created);
        else onMessagesSaved();
      }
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
    void runAnswer(question, answerId, mode, false);
  };

  /** Ask a question again. The new answer takes the place of the old one. */
  const retry = (messageId: string, mode: ConversationMode) => {
    if (loading) return;
    const plan = planRetry(messages, messageId, crypto.randomUUID());
    if (!plan || !plan.question.trim()) return;
    setMessages(plan.messages);
    void runAnswer(plan.question.trim(), plan.answerId, mode, true);
  };

  /** Stop the running answer and keep the text that has arrived. */
  const stop = () => {
    if (!loading || !streamRef.current) return;
    updateMessage(streamRef.current.answerId, (msg) => ({ ...msg, streaming: false, interrupted: true }));
    streamRef.current.controller.abort();
  };

  return { messages, loading, rateLimitWaits, send, retry, stop };
}
