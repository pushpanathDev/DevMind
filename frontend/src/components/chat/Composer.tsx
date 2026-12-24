"use client";

import { useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import { ArrowUp, Square } from "lucide-react";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import type { ConversationMode } from "@/lib/types";

const MAX_HEIGHT_PX = 160;

const MODES: { mode: ConversationMode; name: string; text: string }[] = [
  { mode: "rag", name: "Quick", text: "One fast search" },
  { mode: "agent", name: "Agent", text: "Follows calls across files" },
];

const SQUARE_BUTTON =
  "ml-auto grid h-11 w-11 flex-shrink-0 place-items-center rounded-[9px] bg-dm-text-1 text-dm-base transition-opacity hover:opacity-90 lg:h-9 lg:w-9";

export interface ComposerHandle {
  /** Puts a question into the box without sending it. */
  fill: (question: string) => void;
}

interface Props {
  ref: React.Ref<ComposerHandle>;
  placeholder: string;
  /** Questions to show after "Try: " while the box is empty. They change every few seconds. */
  suggestions?: string[];
  rows: number;
  mode: ConversationMode;
  loading: boolean;
  onModeChange: (mode: ConversationMode) => void;
  onAsk: (question: string) => void;
  onStop: () => void;
}

export function Composer({ ref, placeholder, suggestions, rows, mode, loading, onModeChange, onAsk, onStop }: Props) {
  const [text, setText] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [focused, setFocused] = useState(false);
  const [suggestion, setSuggestion] = useState(0);
  const [fading, setFading] = useState(false);

  // The next suggestion fades in after a short fade out. It stays still while the reader types,
  // and for a reader who wants less motion.
  const suggestionKey = suggestions ? suggestions.join("|") : "";
  const still = focused || text !== "" || suggestionKey === "";
  useEffect(() => {
    setSuggestion(0);
    setFading(false);
    if (still || !suggestions || suggestions.length < 2) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const count = suggestions.length;
    let swap: ReturnType<typeof setTimeout> | undefined;
    const timer = setInterval(() => {
      setFading(true);
      swap = setTimeout(() => {
        setSuggestion((now) => (now + 1) % count);
        setFading(false);
      }, 200);
    }, 4000);
    return () => {
      clearInterval(timer);
      clearTimeout(swap);
    };
    // The key stands for the list.
  }, [suggestionKey, still]);

  const shownPlaceholder = suggestions && suggestions.length > 0 ? `Try: ${suggestions[suggestion % suggestions.length]}` : placeholder;

  useKeyboardShortcuts({ onFocusChat: () => inputRef.current?.focus() });

  useImperativeHandle(ref, () => ({
    fill: (question) => {
      setText(question);
      inputRef.current?.focus();
    },
  }), []);

  // Runs after every render, because the text or the width can have changed.
  useLayoutEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, MAX_HEIGHT_PX)}px`;
  });

  const ask = () => {
    if (loading || !text.trim()) return;
    onAsk(text);
    setText("");
  };

  return (
    <form
      aria-label="Ask a question"
      onSubmit={(e) => {
        e.preventDefault();
        ask();
      }}
      className="rounded-xl border border-dm-border-strong bg-dm-surface pb-2 pl-3.5 pr-2 pt-1.5 transition-colors has-[textarea:focus-visible]:border-dm-accent"
    >
      <label htmlFor="question" className="sr-only">Your question</label>
      <textarea
        id="question"
        ref={inputRef}
        rows={rows}
        value={text}
        placeholder={shownPlaceholder}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
          e.preventDefault();
          ask();
        }}
        className={`block w-full resize-none bg-transparent py-2 text-base leading-normal text-dm-text-1 outline-none placeholder:text-dm-text-3 placeholder:transition-opacity placeholder:duration-200 lg:text-[15.5px] ${fading ? "placeholder:opacity-0" : ""}`}
      />
      <div className="-ml-1.5 flex items-center gap-3">
        <div role="group" aria-label="Answer mode" className="flex flex-shrink-0 gap-0.5 text-sm">
          {MODES.map((item) => (
            <button
              key={item.mode}
              type="button"
              onClick={() => onModeChange(item.mode)}
              aria-pressed={item.mode === mode}
              className={`min-h-11 min-w-14 rounded-[9px] font-semibold transition-colors lg:min-h-8 ${
                item.mode === mode ? "bg-dm-raised" : "text-dm-text-2 hover:text-dm-text-1"
              }`}
            >
              {item.name}
            </button>
          ))}
        </div>
        <span className="min-w-0 text-[13.5px] leading-snug text-dm-text-3">
          {MODES.find((item) => item.mode === mode)?.text}
        </span>
        {/* The keys keep them apart: a reused Stop button would submit the form with the same click. */}
        {loading ? (
          <button key="stop" type="button" onClick={onStop} aria-label="Stop the answer" title="Stop" className={SQUARE_BUTTON}>
            <Square aria-hidden="true" className="h-3.5 w-3.5 fill-current" />
          </button>
        ) : (
          <button key="send" type="submit" aria-label="Send question" title="Ask" aria-disabled={!text.trim()} className={SQUARE_BUTTON}>
            <ArrowUp aria-hidden="true" className="h-[18px] w-[18px]" strokeWidth={2.4} />
          </button>
        )}
      </div>
    </form>
  );
}
