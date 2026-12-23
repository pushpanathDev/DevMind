"use client";

import { useEffect, useMemo, useRef } from "react";
import { type CodeKind, colorCode } from "@/lib/codeColors";
import { type LineRange, numberLines } from "@/lib/sources";
import type { ContextChunk } from "@/lib/types";

const KIND_CLASS: Record<CodeKind, string> = {
  plain: "",
  keyword: "text-dm-code-keyword",
  string: "text-dm-code-string",
  comment: "text-dm-text-3",
};

/** The code of one source with its line numbers. Scrolls to the highlighted lines. */
export function SourceCode({ chunk, highlight }: { chunk: ContextChunk; highlight: LineRange | null }) {
  const boxRef = useRef<HTMLDivElement>(null);
  const firstHitRef = useRef<HTMLDivElement>(null);

  const lines = useMemo(() => numberLines(chunk), [chunk]);
  const colored = useMemo(() => colorCode(chunk.code.split("\n"), chunk.language), [chunk]);
  const isHit = (number: number | null) =>
    highlight !== null && number !== null && number >= highlight.start && number <= highlight.end;
  const firstHit = lines.findIndex((line) => isHit(line.number));

  const rowClass = (number: number | null) => {
    if (isHit(number)) return "bg-dm-accent/[.13]";
    return firstHit >= 0 ? "opacity-75" : "";
  };

  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const top = firstHitRef.current?.offsetTop ?? 0;
    box.scrollTop = Math.max(0, top - box.clientHeight / 4);
  }, [chunk, firstHit]);

  return (
    <div ref={boxRef} tabIndex={0} aria-label="Code of this source" role="region" className="relative min-h-0 flex-1 overflow-auto py-3.5 font-mono text-[13.5px] leading-[1.8] -outline-offset-2">
      {lines.map((line, index) => (
        <div
          key={index}
          ref={index === firstHit ? firstHitRef : undefined}
          className={`flex w-max min-w-full gap-[18px] pl-2 pr-[22px] ${rowClass(line.number)}`}
        >
          <span className="w-9 flex-shrink-0 select-none text-right text-dm-text-3">{line.number}</span>
          <span className={`whitespace-pre ${line.number === null ? "text-dm-text-3" : ""}`}>
            {colored[index].map((part, at) => (
              <span key={at} className={KIND_CLASS[part.kind]}>{part.text}</span>
            ))}
            {line.text === "" && " "}
          </span>
        </div>
      ))}
    </div>
  );
}
