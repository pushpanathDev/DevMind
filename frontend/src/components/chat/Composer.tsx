"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { ArrowUp, Square } from "lucide-react";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import type { ConversationMode } from "@/lib/types";

const ONE_ROW_PX = 44;
const MAX_HEIGHT_PX = 160;

const MODES: { mode: ConversationMode; name: string; text: string }[] = [
  { mode: "rag", name: "Quick", text: "One search, about 7 s." },
  { mode: "agent", name: "Agent", text: "Follows code across files, about 17 s." },
];

interface Props {
  placeholder: string;
  mode: ConversationMode;
  loading: boolean;
  onModeChange: (mode: ConversationMode) => void;
  onAsk: (question: string) => void;
  onStop: () => void;
}

export function Composer({ placeholder, mode, loading, onModeChange, onAsk, onStop }: Props) {
  const [text, setText] = useState("");
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useKeyboardShortcuts({ onFocusChat: () => inputRef.current?.focus() });

  // Runs after every render, because the text or the width can have changed.
  // Text that does not fit next to the buttons gets the full width above them.
  useLayoutEffect(() => {
    const input = inputRef.current;
    if (!input) return;
    input.style.flexBasis = "";
    input.style.height = "auto";
    const oneRow = !text || input.scrollHeight <= ONE_ROW_PX;
    if (!oneRow) input.style.flexBasis = "100%";
    input.style.height = `${oneRow ? ONE_ROW_PX : Math.min(input.scrollHeight, MAX_HEIGHT_PX)}px`;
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
      className="flex flex-wrap items-end gap-x-2.5 gap-y-1.5 rounded-2xl border border-dm-border-strong bg-dm-surface p-2 transition-colors has-[textarea:focus-visible]:border-dm-accent"
    >
      <label htmlFor="question" className="sr-only">Your question</label>
      <textarea
        id="question"
        ref={inputRef}
        rows={1}
        value={text}
        placeholder={placeholder}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
          e.preventDefault();
          ask();
        }}
        className="min-w-0 flex-1 basis-full resize-none bg-transparent px-2.5 py-2.5 text-base leading-normal text-dm-text-1 outline-none placeholder:whitespace-nowrap placeholder:text-dm-text-3 sm:basis-0"
      />
      <div className="ml-auto flex items-center gap-2.5 max-sm:w-full">
        <div role="group" aria-label="Answer mode" className="flex flex-shrink-0 rounded-[11px] bg-dm-base p-[3px]">
          {MODES.map((item) => (
            <button
              key={item.mode}
              type="button"
              onClick={() => onModeChange(item.mode)}
              aria-pressed={item.mode === mode}
              title={item.text}
              className={`min-h-11 min-w-[70px] rounded-[9px] text-[15px] font-semibold transition-colors lg:min-h-[38px] ${
                item.mode === mode ? "bg-dm-text-1 text-dm-base" : "text-dm-text-2 hover:text-dm-text-1"
              }`}
            >
              {item.name}
            </button>
          ))}
        </div>
        {/* Phones have no tooltips. */}
        <span className="min-w-0 flex-1 text-[13px] leading-snug text-dm-text-2 sm:hidden">
          {MODES.find((item) => item.mode === mode)?.text}
        </span>
        {/* The keys keep them apart: a reused Stop button would submit the form with the same click. */}
        {loading ? (
          <button
            key="stop"
            type="button"
            onClick={onStop}
            aria-label="Stop the answer"
            title="Stop"
            className="grid h-11 w-11 flex-shrink-0 place-items-center rounded-xl bg-dm-text-1 text-dm-base transition-opacity hover:opacity-90"
          >
            <Square aria-hidden="true" className="h-4 w-4 fill-current" />
          </button>
        ) : (
          <button
            key="send"
            type="submit"
            aria-label="Send question"
            aria-disabled={!text.trim()}
            className="grid h-11 w-11 flex-shrink-0 place-items-center rounded-xl bg-dm-text-1 text-dm-base transition-opacity hover:opacity-90"
          >
            <ArrowUp aria-hidden="true" className="h-5 w-5" strokeWidth={2.4} />
          </button>
        )}
      </div>
    </form>
  );
}
