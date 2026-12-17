"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import {
  Send,
  Loader2,
  Bot,
  Download,
} from "lucide-react";
import { exportConversationMarkdown } from "@/lib/api";
import {
  createStreamWatchdog,
  STREAM_DEADLINE_MS,
  STREAM_INACTIVITY_MS,
  streamTimeoutMessage,
} from "@/lib/streamWatchdog";
import type {
  ChatMessage,
  Citation,
  ContextChunk,
  ConversationOut,
  ConversationWithMessages,
} from "@/lib/types";
import {
  queryStream,
  createConversation,
  conversationQueryStream,
} from "@/lib/api";
import { EmptyState } from "./chat/EmptyState";
import { MessageBubble, RateLimitBubble } from "./chat/MessageBubble";
import { ContextPanel } from "./ContextPanel";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";

/* ─── Thinking indicator ─────────────────────────────────────── */
function PulsingDots() {
  return (
    <span className="inline-flex items-center gap-0.5 ml-1">
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="h-1 w-1 rounded-full bg-dm-text-3 animate-pulse"
          style={{ animationDelay: `${i * 0.15}s` }}
        />
      ))}
    </span>
  );
}

function ThinkingDots() {
  return (
    <div className="flex gap-3 animate-fade-up">
      <div className="flex-shrink-0 h-7 w-7 rounded-lg bg-dm-elevated border border-dm-border flex items-center justify-center mt-0.5">
        <Bot className="h-3.5 w-3.5 text-dm-text-3" />
      </div>
      <div className="flex items-center gap-2.5 rounded-2xl rounded-tl-sm border border-dm-border bg-dm-surface px-4 py-2.5">
        <Loader2 className="h-3 w-3 animate-spin text-dm-accent flex-shrink-0" />
        <span className="text-[12px] text-dm-text-3">
          Retrieving context
          <PulsingDots />
        </span>
      </div>
    </div>
  );
}

/* ─── Main component ─────────────────────────────────────────── */
interface Props {
  repoId: string;
  repoName: string;
  /** Set when resuming an existing conversation from the sidebar. */
  conversationId?: string;
  /** Pre-loaded messages from a past conversation (for display on resume). */
  loadedConversation?: ConversationWithMessages;
  /** Called once on first message of a new session — passes the new ConversationOut. */
  onConversationCreated?: (conv: ConversationOut) => void;
  /** Called after a message pair is persisted (to refresh sidebar counts). */
  onMessagesSaved?: () => void;
}

export function ChatInterface({
  repoId,
  repoName,
  conversationId,
  loadedConversation,
  onConversationCreated,
  onMessagesSaved,
}: Props) {
  // Seed messages from a loaded past conversation
  const seedMessages = (): ChatMessage[] => {
    if (!loadedConversation) return [];
    return loadedConversation.messages.map((m, index) => ({
      id: m.id,
      role: m.role as "user" | "assistant",
      content: m.content,
      citations: m.citations as Citation[],
      contexts: m.contexts ?? [],
      confidence: m.confidence ?? null,
      confidence_label: m.confidence_label ?? null,
      streaming: false,
      interrupted: m.interrupted ?? false,
      responseInterrupted:
        m.role === "user" &&
        (!loadedConversation.messages[index + 1] ||
          loadedConversation.messages[index + 1].role === "user"),
      timestamp: new Date(m.created_at),
    }));
  };

  const [messages, setMessages] = useState<ChatMessage[]>(seedMessages);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [activeCitation, setActiveCitation] = useState<number | null>(null);
  const [panelContexts, setPanelContexts] = useState<ContextChunk[] | null>(
    null,
  );
  // Tracks the active conversation ID for the current session
  const activeConvIdRef = useRef<string | null>(conversationId ?? null);

  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  // Keeps any partial answer (flagged interrupted); shows `fallback` only when nothing arrived.
  function markMessageFailed(id: string, fallback: string, extra?: Partial<ChatMessage>) {
    setMessages((m) =>
      m.map((msg) =>
        msg.id === id
          ? {
              ...msg,
              ...extra,
              role: msg.content ? "assistant" as const : "error" as const,
              content: msg.content || fallback,
              streaming: false,
              interrupted: !!msg.content,
            }
          : msg,
      ),
    );
  }

  // Hydrate when the API-loaded conversation arrives or changes after mount.
  useEffect(() => {
    if (!loadedConversation) return;
    setMessages(seedMessages());
    activeConvIdRef.current = loadedConversation.id;
  }, [loadedConversation, conversationId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  // `/` focuses chat, Escape closes context panel
  useKeyboardShortcuts({
    onFocusChat: () => inputRef.current?.focus(),
    onEscape: () => {
      setPanelContexts(null);
      setActiveCitation(null);
    },
  });

  /* ── Standard RAG send — real token streaming ─────────────── */
  const sendRag = useCallback(
    async (question: string, replaceAssistantId?: string) => {
      // Cancel any previous stream
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const ragMsgId = crypto.randomUUID();

      setMessages((m) => {
        if (replaceAssistantId) {
          const replacement = m.map((msg) =>
            msg.id === replaceAssistantId
              ? {
                  ...msg,
                  role: "assistant" as const,
                  content: "",
                  citations: [],
                  contexts: [],
                  confidence: null,
                  rewritten_queries: [],
                  streaming: true,
                  interrupted: false,
                }
              : msg,
          );
          return replacement.some((msg) => msg.id === replaceAssistantId)
            ? replacement
            : [
                ...replacement,
                {
                  id: replaceAssistantId,
                  role: "assistant" as const,
                  content: "",
                  citations: [],
                  contexts: [],
                  confidence: null,
                  rewritten_queries: [],
                  streaming: true,
                  timestamp: new Date(),
                },
              ];
        }
        return [
          ...m,
          {
            id: crypto.randomUUID(),
            role: "user" as const,
            content: question,
            timestamp: new Date(),
          },
          {
            id: ragMsgId,
            role: "assistant" as const,
            content: "",
            confidence: null,
            streaming: true,
            timestamp: new Date(),
          },
        ];
      });
      const targetMsgId = replaceAssistantId ?? ragMsgId;
      setInput("");
      setLoading(true);
      setActiveCitation(null);
      setPanelContexts(null);

      let receivedDone = false;
      let receivedError = false;
      const watchdog = createStreamWatchdog({
        inactivityMs: STREAM_INACTIVITY_MS,
        deadlineMs: STREAM_DEADLINE_MS,
        onTimeout: (reason) => {
          console.warn(`[RAG] stream ${reason} timeout — aborting`);
          receivedError = true;
          markMessageFailed(targetMsgId, streamTimeoutMessage(reason));
          setLoading(false);
          controller.abort();
        },
      });
      try {
        let newlyCreatedConversation: ConversationOut | undefined;
        // Create a conversation on the first message if we don't have one yet
        if (!activeConvIdRef.current) {
          try {
            const conv = await createConversation(
              repoId,
              question.slice(0, 80),
            );
            activeConvIdRef.current = conv.id;
            newlyCreatedConversation = conv;
          } catch {
            /* if conv creation fails, fall through to stateless streaming */
          }
        }

        const streamFn = activeConvIdRef.current
          ? (onEvent: Parameters<typeof queryStream>[2], signal: AbortSignal) =>
              conversationQueryStream(
                repoId,
                activeConvIdRef.current!,
                question,
                onEvent,
                signal,
              )
          : (onEvent: Parameters<typeof queryStream>[2], signal: AbortSignal) =>
              queryStream(repoId, question, onEvent, signal);

        const streamPromise = streamFn((evt) => {
          watchdog.onEvent();
          if (evt.type === "meta") {
            // Retrieval done — citations and contexts available immediately
            setMessages((m) =>
              m.map((msg) =>
                msg.id === targetMsgId
                  ? {
                      ...msg,
                      citations: evt.citations ?? [],
                      contexts: evt.contexts ?? [],
                      confidence: evt.confidence ?? null,
                      confidence_label: evt.confidence_label ?? null,
                      rewritten_queries: evt.rewritten_queries ?? [],
                    }
                  : msg,
              ),
            );
          } else if (evt.type === "meta_update") {
            setMessages((m) =>
              m.map((msg) =>
                msg.id === targetMsgId
                  ? {
                      ...msg,
                      confidence: evt.confidence ?? null,
                      confidence_label: evt.confidence_label ?? null,
                    }
                  : msg,
              ),
            );
          } else if (evt.type === "token") {
            // Append token to content — real streaming, no typewriter simulation
            setMessages((m) =>
              m.map((msg) =>
                msg.id === targetMsgId
                  ? { ...msg, content: msg.content + (evt.text ?? "") }
                  : msg,
              ),
            );
          } else if (evt.type === "replace") {
            // Same answer with model citation markers turned into [file:start-end].
            setMessages((m) =>
              m.map((msg) =>
                msg.id === targetMsgId ? { ...msg, content: evt.text ?? msg.content } : msg,
              ),
            );
          } else if (evt.type === "done") {
            receivedDone = true;
            setMessages((m) =>
              m.map((msg) =>
                msg.id === targetMsgId ? { ...msg, streaming: false } : msg,
              ),
            );
            onMessagesSaved?.();
          } else if (evt.type === "rate_limit") {
            receivedError = true;
            setMessages((m) =>
              m.map((msg) =>
                msg.id === targetMsgId
                  ? {
                      ...msg,
                      role: "rate_limit" as const,
                      retry_after: evt.retry_after ?? 60,
                      content: evt.content ?? "Rate limited",
                      streaming: false,
                    }
                  : msg,
              ),
            );
          } else if (evt.type === "error") {
            receivedError = true;
            markMessageFailed(targetMsgId, evt.content ?? "Something went wrong. Please try again.");
          }
        }, controller.signal);
        // Start the stream request on the new conversation before switching the page's
        // active conversation state. The stream callback is now bound to this component.
        if (newlyCreatedConversation) onConversationCreated?.(newlyCreatedConversation);
        await streamPromise;
        if (!receivedDone && !receivedError) {
          console.warn("[RAG] stream ended without done/error event");
          markMessageFailed(targetMsgId, "Connection lost — the stream ended unexpectedly. Please try again.");
        }
      } catch (err) {
        if ((err as Error).name === "AbortError") return;
        console.error("[RAG] stream exception:", err);
        setLoading(false);
        markMessageFailed(targetMsgId, `Something went wrong: ${(err as Error).message ?? "unknown error"}`);
      } finally {
        watchdog.stop();
        setLoading(false);
        setTimeout(() => inputRef.current?.focus(), 80);
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [repoId, onConversationCreated, onMessagesSaved],
  );

  const send = useCallback(
    (question: string) => {
      if (!question.trim() || loading) return;
      sendRag(question.trim());
    },
    [loading, sendRag],
  );

  const retryInPlace = useCallback(
    (question: string, assistantId: string) => {
      if (!question.trim() || loading) return;
      const assistantMessage = messages.find((msg) => msg.id === assistantId);
      if (
        assistantMessage?.role === "error" ||
        (assistantMessage?.role === "assistant" &&
          (assistantMessage.interrupted ||
            (!assistantMessage.content && assistantMessage.streaming === false)))
      ) {
        setMessages((current) =>
          current.filter((msg) => msg.id !== assistantId),
        );
      }
      sendRag(question.trim(), assistantId);
    },
    [loading, messages, sendRag],
  );

  const openPanel = (contexts: ContextChunk[], citIdx = 0) => {
    setPanelContexts([...contexts]);
    setActiveCitation(citIdx);
  };

  const activeAssistantMessage = [...messages]
    .reverse()
    .find((msg) => msg.role === "assistant" && msg.streaming === true);
  const waitingForFirstToken =
    !!activeAssistantMessage && activeAssistantMessage.content.length === 0;

  return (
    <div className="flex h-full">
      {/* Chat column */}
      <div className="flex flex-1 flex-col min-w-0">
        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-6 space-y-6">
          {messages.length === 0 ? (
            <EmptyState repoName={repoName} onSuggest={(q) => send(q)} />
          ) : (
            messages.map((msg, index) => {
              // Rate limit messages get their own specialised component
              if (msg.role === "rate_limit") {
                return (
                  <RateLimitBubble
                    key={msg.id}
                    retryAfter={msg.retry_after ?? 60}
                  />
                );
              }
              return (
                <MessageBubble
                  key={msg.id}
                  msg={msg}
                  onRetry={(question) => {
                    if (msg.role === "user") {
                      const followingMessage = messages[index + 1];
                      if (
                        followingMessage &&
                        followingMessage.role !== "user" &&
                        followingMessage.role !== "rate_limit"
                      ) {
                        retryInPlace(msg.content || question, followingMessage.id);
                      } else if (
                        msg.responseInterrupted ||
                        msg.interrupted ||
                        (!msg.content && msg.streaming === false)
                      ) {
                        send(msg.content || question);
                      }
                      return;
                    }

                    const previousUser = messages
                      .slice(0, index)
                      .reverse()
                      .find((candidate) => candidate.role === "user");
                    const retryQuestion = previousUser?.content;
                    if (
                      retryQuestion &&
                      (msg.role === "error" ||
                        msg.interrupted ||
                        (!msg.content && msg.streaming === false))
                    ) {
                      retryInPlace(retryQuestion, msg.id);
                    }
                  }}
                  activeCitation={activeCitation}
                  onCitationClick={(i) => {
                    // Use this rendered message's restored contexts directly. The
                    // repository totals shown elsewhere are index stats, not the
                    // chunks that support this particular answer.
                    const contexts = msg.contexts ?? [];
                    const citation = msg.citations?.[i];
                    const contextIndex = citation
                      ? contexts.findIndex(
                          (context) =>
                            context.file === citation.file &&
                            context.start_line <= citation.end_line &&
                            context.end_line >= citation.start_line,
                        )
                      : -1;
                    openPanel(contexts, contextIndex >= 0 ? contextIndex : i);
                  }}
                  onViewContext={(ctx) => openPanel(ctx, 0)}
                  onInlineCiteClick={(raw, ctxs) => {
                    const [filePart, linesPart] = raw
                      .split("|")
                      .reverse()[0]
                      .split(":");
                    const file = filePart.trim();
                    const [startStr] = (linesPart ?? "").split("-");
                    const start = parseInt(startStr, 10);
                    const idx = ctxs.findIndex(
                      (c) =>
                        (c.file.endsWith(file) || file.endsWith(c.file)) &&
                        (!start ||
                          (c.start_line <= start + 5 &&
                            c.end_line >= start - 5)),
                    );
                    openPanel(ctxs, idx >= 0 ? idx : 0);
                  }}
                />
              );
            })
          )}
          {/* Show spinner until the first token arrives */}
          {loading && waitingForFirstToken && <ThinkingDots />}
          <div ref={bottomRef} />
        </div>

        {/* Input bar */}
        <div className="border-t border-dm-border bg-dm-base px-4 pt-3 pb-4">
          {/* Toolbar row */}
          <div className="flex items-center gap-2 mb-2.5">
            <span className="text-[10px] text-dm-text-3/40 hidden sm:block">
              hybrid BM25 + dense · Groq gpt-oss-120b
            </span>

            {/* Export button — right aligned */}
            {messages.length > 0 && (
              <button
                onClick={() => {
                  const md = exportConversationMarkdown(messages, repoName);
                  const blob = new Blob([md], { type: "text/markdown" });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement("a");
                  a.href = url;
                  a.download = `devmind-${repoName}-chat.md`;
                  a.click();
                  URL.revokeObjectURL(url);
                }}
                className="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-dm-border px-2.5 py-1.5 text-[10px] text-dm-text-3 hover:text-dm-text-1 hover:border-dm-border-hover transition-colors"
                title="Export as Markdown"
              >
                <Download className="h-3 w-3" />
                <span className="hidden sm:inline">Export</span>
              </button>
            )}
          </div>

          {/* Input row */}
          <div className="flex items-end gap-2.5">
            <div className="flex-1 relative">
              <textarea
                ref={inputRef}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    send(input);
                  }
                }}
                disabled={loading}
                placeholder="Ask anything about this codebase…"
                rows={1}
                style={{ minHeight: "44px", maxHeight: "140px" }}
                className="w-full resize-none overflow-y-auto rounded-xl border border-dm-border bg-dm-surface px-4 py-3 text-[13px] text-dm-text-1 placeholder-dm-text-3/60 focus:border-dm-accent/50 focus:outline-none disabled:opacity-40 transition-colors leading-relaxed"
                onInput={(e) => {
                  const t = e.currentTarget;
                  t.style.height = "auto";
                  t.style.height = `${Math.min(t.scrollHeight, 140)}px`;
                }}
              />
            </div>
            <button
              onClick={() => send(input)}
              disabled={loading || !input.trim()}
              className="h-11 w-11 flex-shrink-0 flex items-center justify-center rounded-xl bg-dm-accent hover:bg-dm-accent-hover text-white shadow-sm disabled:opacity-25 disabled:cursor-not-allowed transition-all active:scale-95"
            >
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Context panel */}
      {panelContexts && (
        <div className="hidden lg:flex w-[420px] flex-shrink-0 flex-col border-l border-dm-border bg-dm-surface/90 backdrop-blur-sm">
          <ContextPanel
            contexts={panelContexts}
            focusedIndex={activeCitation ?? undefined}
            onClose={() => {
              setPanelContexts(null);
              setActiveCitation(null);
            }}
          />
        </div>
      )}
    </div>
  );
}
