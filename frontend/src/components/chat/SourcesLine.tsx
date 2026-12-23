"use client";

import { useRef } from "react";
import { ChevronDown } from "lucide-react";
import { Popover } from "@/components/Popover";
import { fileName, filesUsed, foundBy, lineLabel, matchText, type SourceSelection, symbolName } from "@/lib/sources";
import type { ChatMessage } from "@/lib/types";

interface Props {
  answer: ChatMessage;
  /** The open source, when it belongs to this answer. */
  source: SourceSelection | null;
  onOpenSource: (source: SourceSelection, trigger: HTMLElement) => void;
}

/** Under an answer: how well the code matches the question, and the list of its sources. */
export function SourcesLine({ answer, source, onOpenSource }: Props) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  const contexts = answer.contexts ?? [];

  return (
    <div className="flex flex-wrap items-center gap-x-5 text-sm text-dm-text-2">
      {answer.confidence_label && (
        <span title="How closely the code matches the question, not proof that the answer is right." className="cursor-help">
          {matchText(answer.confidence_label)}
        </span>
      )}
      {contexts.length > 0 && (
        <Popover
          buttonRef={buttonRef}
          button={<>{filesUsed(contexts)}<ChevronDown aria-hidden="true" className="h-4 w-4" /></>}
          buttonClass="inline-flex min-h-11 items-center gap-1.5 transition-colors hover:text-dm-text-1"
          panelClass="left-0 top-full max-h-72 w-[min(380px,calc(100vw-48px))]"
        >
          {(close) => (
            <ul aria-label="Sources of this answer">
              {contexts.map((chunk, index) => (
                <li key={index}>
                  <button
                    type="button"
                    title={chunk.file}
                    aria-current={source?.index === index ? "true" : undefined}
                    onClick={() => {
                      close();
                      onOpenSource({ answerId: answer.id, index, lines: null }, buttonRef.current!);
                    }}
                    className={`w-full px-3.5 py-2 text-left text-[13px] leading-normal text-dm-text-3 -outline-offset-2 transition-colors hover:bg-dm-border ${source?.index === index ? "bg-dm-elevated" : ""}`}
                  >
                    <span className="flex items-baseline gap-3 font-mono">
                      <span className="min-w-0 flex-1 text-dm-text-1 [overflow-wrap:anywhere]">{fileName(chunk.file)}</span>
                      {lineLabel(chunk.start_line, chunk.end_line)}
                    </span>
                    <span className="[overflow-wrap:anywhere]">
                      {chunk.symbol && <span className="text-dm-text-2">{symbolName(chunk)} · </span>}
                      {foundBy(chunk.sources)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Popover>
      )}
    </div>
  );
}
