"use client";

import { useState, useRef, useEffect } from "react";
import {
  Send,
  Loader2,
  Bot,
  Download,
} from "lucide-react";
import { exportConversationMarkdown } from "@/lib/api";
import type {
  ContextChunk,
  ConversationOut,
  ConversationWithMessages,
} from "@/lib/types";
import { EmptyState } from "./chat/EmptyState";
import { MessageBubble, RateLimitBubble } from "./chat/MessageBubble";
import { ContextPanel } from "./ContextPanel";
import { useChat } from "@/hooks/useChat";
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
  onConversationCreated: (conv: ConversationOut) => void;
  /** Called after a message pair is persisted (to refresh sidebar counts). */
  onMessagesSaved: () => void;
}

export function ChatInterface({
  repoId,
  repoName,
  conversationId,
  loadedConversation,
  onConversationCreated,
  onMessagesSaved,
}: Props) {
  const [input, setInput] = useState("");
  const [activeCitation, setActiveCitation] = useState<number | null>(null);
  const [panelContexts, setPanelContexts] = useState<ContextChunk[] | null>(
    null,
  );
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const closePanel = () => {
    setPanelContexts(null);
    setActiveCitation(null);
  };

  const { messages, loading, rateLimitWaits, send, retry } = useChat({
    repoId,
    conversationId,
    loadedConversation,
    onConversationCreated,
    onMessagesSaved,
    onStart: () => {
      setInput("");
      closePanel();
    },
    onEnd: () => {
      setTimeout(() => inputRef.current?.focus(), 80);
    },
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  // `/` focuses chat, Escape closes context panel
  useKeyboardShortcuts({
    onFocusChat: () => inputRef.current?.focus(),
    onEscape: closePanel,
  });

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
            <EmptyState repoName={repoName} onSuggest={send} />
          ) : (
            messages.map((msg) => {
              // Rate limit messages get their own specialised component
              if (msg.role === "rate_limit") {
                return (
                  <RateLimitBubble
                    key={msg.id}
                    retryAfter={msg.retry_after ?? 60}
                    remaining={rateLimitWaits[msg.id] ?? 0}
                    onRetry={() => retry(msg.id)}
                  />
                );
              }
              return (
                <MessageBubble
                  key={msg.id}
                  msg={msg}
                  onRetry={() => retry(msg.id)}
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
            onClose={closePanel}
          />
        </div>
      )}
    </div>
  );
}
