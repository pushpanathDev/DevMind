"use client";

import { useState, useEffect, useCallback, memo } from "react";
import {
  Bot,
  User,
  Cpu,
  Copy,
  Check,
  AlertTriangle,
  RefreshCw,
  Clock,
  WifiOff,
  ChevronRight,
  ChevronDown,
} from "lucide-react";
import type { ChatMessage, Citation, ContextChunk } from "@/lib/types";
import { CitationBadge } from "../CitationBadge";
import { renderMarkdown, StreamingAnswerText } from "./Markdown";

/* ─── Answer renderer ─────────────────────────────────────── */
const TypewriterAnswer = memo(function TypewriterAnswer({
  text,
  streaming,
  onInlineCiteClick,
}: {
  text: string;
  streaming: boolean;
  onInlineCiteClick: (raw: string) => void;
}) {
  const [hasStreamed, setHasStreamed] = useState(streaming);
  const [queueDrained, setQueueDrained] = useState(false);
  useEffect(() => {
    if (streaming) {
      setHasStreamed(true);
      setQueueDrained(false);
    }
  }, [streaming]);

  const showCursor = streaming && text.length > 0;
  const showStreamingText = streaming || (hasStreamed && !queueDrained);
  const handleQueueDrained = useCallback(() => setQueueDrained(true), []);

  return (
    <div className="answer-prose">
      {showStreamingText ? (
        <StreamingAnswerText
          text={text}
          streamingDone={!streaming}
          onDrained={handleQueueDrained}
          onInlineCiteClick={onInlineCiteClick}
        />
      ) : (
        renderMarkdown(text, onInlineCiteClick)
      )}
      {showCursor && <span className="cursor-blink" />}
    </div>
  );
});

function CopyAnswerButton({ answer }: { answer: string }) {
  const [copied, setCopied] = useState(false);

  const copyAnswer = async () => {
    await navigator.clipboard.writeText(answer);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <button
      onClick={copyAnswer}
      className="inline-flex items-center gap-1.5 rounded-lg border border-dm-border bg-dm-elevated px-2.5 py-1 text-[10px] font-mono text-dm-text-3 hover:text-dm-text-1 hover:border-dm-border-hover transition-colors"
      title="Copy answer"
    >
      {copied ? (
        <Check className="h-3 w-3 text-green-400" />
      ) : (
        <Copy className="h-3 w-3" />
      )}
      {copied ? "Copied" : ""}
    </button>
  );
}

/* ─── Message bubble ─────────────────────────────────────────── */
export function MessageBubble({
  msg,
  onRetry,
  onCitationClick,
  activeCitation,
  onViewContext,
  onInlineCiteClick,
}: {
  msg: ChatMessage;
  onRetry: (question: string) => void;
  onCitationClick: (i: number) => void;
  activeCitation: number | null;
  onViewContext: (contexts: ContextChunk[]) => void;
  onInlineCiteClick: (raw: string, contexts: ContextChunk[]) => void;
}) {
  const isUser = msg.role === "user";
  const isError = msg.role === "error";
  const [copiedQuestion, setCopiedQuestion] = useState(false);

  const copyQuestion = async () => {
    await navigator.clipboard.writeText(msg.content);
    setCopiedQuestion(true);
    window.setTimeout(() => setCopiedQuestion(false), 2000);
  };

  return (
    <div
      className={`flex gap-3 ${isUser ? "flex-row-reverse" : "flex-row"} animate-fade-up`}
    >
      {/* Avatar */}
      <div
        className={`relative flex-shrink-0 h-7 w-7 rounded-lg flex items-center justify-center mt-0.5
        ${
          isUser
            ? "bg-dm-accent"
            : isError
              ? "bg-red-500/10 border border-red-500/20"
              : "bg-dm-elevated border border-dm-border"
        }`}
      >
        {isUser ? (
          <User className="h-3.5 w-3.5 text-white" />
        ) : (
          <Bot
            className={`h-3.5 w-3.5 ${isError ? "text-red-400" : "text-dm-text-3"}`}
          />
        )}
      </div>

      {/* Bubble */}
      <div
        className={`min-w-0 max-w-[84%] ${isUser ? "items-end" : "items-start"} flex flex-col gap-0`}
      >
        <div
          className={`rounded-2xl px-4 py-3 ${
            isUser
              ? "rounded-tr-sm bg-dm-accent text-white text-[13px] font-medium leading-relaxed"
              : isError
                ? "rounded-tl-sm bg-red-500/5 border border-red-500/15 text-red-400 text-[13px]"
                : "rounded-tl-sm bg-dm-surface border border-dm-border"
          }`}
        >
          {msg.role === "assistant" ? (
            <>
              <TypewriterAnswer
                text={msg.content}
                streaming={!!msg.streaming}
                onInlineCiteClick={(raw) =>
                  onInlineCiteClick(raw, msg.contexts ?? [])
                }
              />
              {msg.interrupted && (
                <p className="mt-2 text-[10px] text-dm-text-3">
                  Response interrupted. Retry to generate a complete answer.
                </p>
              )}

              {/* Citation strip */}
              {!msg.streaming && (msg.citations?.length ?? 0) > 0 && (
                <div className="mt-4 pt-3 border-t border-dm-border/60 flex items-center flex-wrap gap-1.5">
                  {msg.citations!.map((c, i) => (
                    <CitationBadge
                      key={`strip-${c.file}-${c.start_line}-${i}`}
                      citation={c}
                      index={i + 1}
                      active={activeCitation === i}
                      onClick={() => onCitationClick(i)}
                    />
                  ))}
                </div>
              )}

              {!msg.streaming && (msg.contexts?.length ?? 0) > 0 && (
                <button
                  onClick={() => onViewContext(msg.contexts!)}
                  className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-dm-border bg-dm-elevated px-2.5 py-1 text-[10px] font-mono text-dm-text-3 hover:text-dm-text-1 hover:border-dm-border-hover transition-colors"
                >
                  <Cpu className="h-3 w-3" />
                  View all {msg.contexts!.length} chunks
                  <ChevronRight className="h-2.5 w-2.5" />
                </button>
              )}

              {(msg.interrupted ||
                (!msg.content && msg.streaming === false)) && (
                <button
                  onClick={() => onRetry("")}
                  className="mt-2 inline-flex items-center gap-1.5 rounded-lg border border-dm-border bg-dm-elevated px-2.5 py-1 text-[10px] text-dm-text-3 hover:text-dm-text-1 hover:border-dm-border-hover transition-colors"
                >
                  <RefreshCw className="h-3 w-3" /> Retry response
                </button>
              )}

              {/* Confidence + rewrites row */}
              {msg.streaming === false &&
                (msg.confidence_label != null ||
                  (msg.rewritten_queries?.length ?? 0) > 0) && (
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    {msg.confidence_label != null && (
                      <ConfidenceBadge label={msg.confidence_label} />
                    )}
                    {(msg.rewritten_queries?.length ?? 0) > 0 && (
                      <RewritesDisclosure queries={msg.rewritten_queries!} />
                    )}
                  </div>
                )}

{!msg.streaming && !!msg.content && (
  <div className="mt-2 flex items-center gap-1.5">
    <CopyAnswerButton answer={msg.content} />
  </div>
)}
            </>
          ) : (
            <>
              <p className="text-sm leading-relaxed">{msg.content}</p>
              {msg.responseInterrupted && (
                <p className="mt-2 border-t border-white/10 pt-2 text-[11px] text-white/60">
                  Response interrupted before an answer was saved.
                </p>
              )}
              <div className="mt-2 flex items-center justify-end gap-1 border-t border-white/10 pt-2">
                <button
                  onClick={() => onRetry(msg.content)}
                  title="Retry question"
                  aria-label="Retry question"
                  className="rounded-md p-1.5 text-white/60 hover:bg-white/10 hover:text-white transition-colors"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                </button>
                <button
                  onClick={copyQuestion}
                  title="Copy question"
                  aria-label="Copy question"
                  className="rounded-md p-1.5 text-white/60 hover:bg-white/10 hover:text-white transition-colors"
                >
                  {copiedQuestion ? <Check className="h-3.5 w-3.5 text-green-300" /> : <Copy className="h-3.5 w-3.5" />}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/* ─── P3.5 Confidence badge ─────────────────────────────────── */
function ConfidenceBadge({ label }: { label: string }) {
  const color =
    label === "High"
      ? "text-emerald-400 border-emerald-500/20 bg-emerald-500/5"
      : label === "Medium"
        ? "text-amber-400 border-amber-500/20 bg-amber-500/5"
        : "text-red-400 border-red-500/20 bg-red-500/5";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-mono ${color}`}
    >
      {label === "Low" && <AlertTriangle className="h-2.5 w-2.5" />}
      {label} confidence
    </span>
  );
}

/* ─── P3.6 Rewrites disclosure ──────────────────────────────── */
function RewritesDisclosure({ queries }: { queries: string[] }) {
  const [open, setOpen] = useState(false);
  if (!queries.length) return null;
  return (
    <div className="mt-1.5">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1 text-[10px] font-mono text-dm-text-3 hover:text-dm-text-2 transition-colors"
      >
        <RefreshCw className="h-2.5 w-2.5" />
        Question rewritten from chat history
        {open ? (
          <ChevronDown className="h-2.5 w-2.5" />
        ) : (
          <ChevronRight className="h-2.5 w-2.5" />
        )}
      </button>
      {open && (
        <div className="mt-1.5 space-y-1">
          {queries.map((q, i) => (
            <div
              key={i}
              className="rounded border border-dm-border bg-dm-surface px-2 py-1 font-mono text-[10px] text-dm-text-2"
            >
              {q}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ─── Rate limit countdown bubble ───────────────────────────── */
export function RateLimitBubble({ retryAfter }: { retryAfter: number }) {
  const [remaining, setRemaining] = useState(Math.ceil(retryAfter));

  useEffect(() => {
    if (remaining <= 0) return;
    const id = setInterval(() => {
      setRemaining((r) => {
        if (r <= 1) {
          clearInterval(id);
          return 0;
        }
        return r - 1;
      });
    }, 1000);
    return () => clearInterval(id);
  }, []);

  const done = remaining <= 0;

  return (
    <div className="flex gap-3 animate-fade-up">
      <div className="flex-shrink-0 h-7 w-7 rounded-lg bg-amber-500/10 border border-amber-500/20 flex items-center justify-center mt-0.5">
        <WifiOff className="h-3.5 w-3.5 text-amber-400" />
      </div>
      <div className="rounded-2xl rounded-tl-sm border border-amber-500/20 bg-amber-500/5 px-4 py-3 max-w-sm">
        <div className="flex items-center gap-2 mb-1.5">
          <span className="text-[13px] font-semibold text-amber-400">
            Groq rate limit reached
          </span>
        </div>
        <p className="text-[12px] text-amber-300/80 leading-relaxed mb-2">
          The free-tier API quota was hit. Your request will be ready to retry
          shortly.
        </p>
        {done ? (
          <div className="inline-flex items-center gap-1.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-400">
            <Check className="h-3 w-3" /> Ready — send your message again
          </div>
        ) : (
          <div className="inline-flex items-center gap-2 rounded-md bg-amber-500/10 border border-amber-500/20 px-2.5 py-1.5 text-[11px] font-mono text-amber-300">
            <Clock className="h-3 w-3 animate-pulse" />
            Retry in{" "}
            <span className="font-bold tabular-nums">{remaining}s</span>
            {/* Progress bar */}
            <span className="ml-1 block w-20 h-1 bg-amber-900/40 rounded-full overflow-hidden">
              <span
                className="block h-full bg-amber-400/60 rounded-full transition-all duration-1000"
                style={{
                  width: `${Math.max(0, (remaining / Math.ceil(retryAfter)) * 100)}%`,
                }}
              />
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
