"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import { CodeBlock } from "../CodeBlock";

/* ─── Inline markdown renderer ─────────────────────────────── */

// Detects [file:10-45] or [repo | file:10-45] citation patterns emitted by the LLM
const CITE_RE = /\[([^\]\n]+?:\d+-\d+)\]/g;

export function renderMarkdown(
  text: string,
  onCiteClick?: (raw: string) => void,
): React.ReactNode[] {
  const lines = text.split("\n");
  const nodes: React.ReactNode[] = [];
  let i = 0;
  let key = 0;

  const splitTableRow = (row: string) => {
    const value = row.trim().replace(/^\|/, "").replace(/\|$/, "");
    const cells: string[] = [];
    let cell = "";
    let escaped = false;
    for (const char of value) {
      if (char === "|" && !escaped) {
        cells.push(cell.trim());
        cell = "";
      } else {
        cell += char;
      }
      escaped = char === "\\" && !escaped;
      if (char !== "\\") escaped = false;
    }
    cells.push(cell.trim());
    return cells.map((part) => part.replace(/\\\|/g, "|"));
  };

  const tableAlign = (cell: string): "left" | "center" | "right" => {
    const left = cell.trim().startsWith(":");
    const right = cell.trim().endsWith(":");
    return left && right ? "center" : right ? "right" : "left";
  };

  const inlineRender = (src: string): React.ReactNode[] => {
    const parts: React.ReactNode[] = [];
    // Split on inline code first, then process each segment
    const codeRe = /(`[^`]+`)/g;
    const segments = src.split(codeRe);
    segments.forEach((seg, si) => {
      if (seg.startsWith("`") && seg.endsWith("`") && seg.length > 2) {
        parts.push(
          <code
            key={si}
            className="rounded-md bg-dm-elevated border border-dm-border px-1.5 py-0.5 font-mono text-[0.82em] text-dm-text-1"
          >
            {seg.slice(1, -1)}
          </code>,
        );
      } else {
        // Detect citation patterns [file:N-M] before bold/italic
        const citeParts = seg.split(CITE_RE);
        citeParts.forEach((cp, ci) => {
          if (CITE_RE.test(`[${cp}]`) || /^[^\]\n]+:\d+-\d+$/.test(cp)) {
            // This segment matched the citation capture group
            if (onCiteClick) {
              parts.push(
                <button
                  key={`${si}-cite-${ci}`}
                  onClick={() => onCiteClick(cp)}
                  className="inline-flex items-center gap-0.5 rounded-md border border-dm-accent/20 bg-dm-accent-subtle px-1.5 py-0.5 font-mono text-[0.78em] text-dm-accent hover:bg-dm-accent/10 transition-colors cursor-pointer"
                  title="View source code"
                >
                  [{cp}]
                </button>,
              );
            } else {
              parts.push(
                <span
                  key={`${si}-cite-${ci}`}
                  className="font-mono text-[0.83em] text-dm-accent"
                >
                  [{cp}]
                </span>,
              );
            }
          } else {
            // Bold / italic rendering
            const bIRe = /(\*\*[^*]+\*\*|\*[^*]+\*|_[^_]+_)/g;
            const bParts = cp.split(bIRe);
            bParts.forEach((bp, bi) => {
              if (bp.startsWith("**") && bp.endsWith("**"))
                parts.push(
                  <strong
                    key={`${si}-${ci}-${bi}`}
                    className="font-semibold text-dm-text-1"
                  >
                    {bp.slice(2, -2)}
                  </strong>,
                );
              else if (
                (bp.startsWith("*") && bp.endsWith("*")) ||
                (bp.startsWith("_") && bp.endsWith("_"))
              )
                parts.push(
                  <em
                    key={`${si}-${ci}-${bi}`}
                    className="italic text-dm-text-2"
                  >
                    {bp.slice(1, -1)}
                  </em>,
                );
              else parts.push(<span key={`${si}-${ci}-${bi}`}>{bp}</span>);
            });
          }
        });
      }
    });
    return parts;
  };

  // Reset lastIndex since we reuse CITE_RE
  CITE_RE.lastIndex = 0;

  while (i < lines.length) {
    const line = lines[i];

    const fence = line.match(/^\s*```\s*([^\s`]*)?.*$/);
    if (fence) {
      const lang = fence[1]?.trim() ?? "";
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) {
        codeLines.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      nodes.push(
        <div key={key++} className="my-2.5">
          <CodeBlock code={codeLines.join("\n")} language={lang || "code"} />
        </div>,
      );
      continue;
    }

    const hMatch = line.match(/^(#{1,3})\s+(.*)/);
    if (hMatch) {
      const level = hMatch[1].length;
      const HTag = level === 1 ? "h2" : level === 2 ? "h3" : "h4";
      const sizeClass =
        level === 1
          ? "text-base font-bold text-dm-text-1 mt-4 mb-2"
          : level === 2
            ? "text-sm font-semibold text-dm-text-1 mt-3 mb-1.5"
            : "text-sm font-medium text-dm-text-1 mt-2 mb-1";
      nodes.push(
        <HTag key={key++} className={sizeClass}>
          {inlineRender(hMatch[2])}
        </HTag>,
      );
      i++;
      continue;
    }

    // GitHub-flavoured Markdown table: header row followed by delimiter row.
    if (
      line.includes("|") &&
      i + 1 < lines.length &&
      splitTableRow(lines[i + 1]).length > 1 &&
      splitTableRow(lines[i + 1]).every((cell) => /^:?-{3,}:?$/.test(cell))
    ) {
      const headers = splitTableRow(line);
      const alignments = splitTableRow(lines[i + 1]).map(tableAlign);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows.push(splitTableRow(lines[i]));
        i++;
      }
      nodes.push(
        <div key={key++} className="my-3 max-w-full overflow-x-auto rounded-lg border border-dm-border">
          <table className="w-full min-w-[32rem] table-auto border-collapse text-left text-xs">
            <thead className="bg-dm-elevated text-dm-text-1">
              <tr>
                {headers.map((header, column) => (
                  <th key={column} style={{ textAlign: alignments[column] ?? "left" }} className="border-b border-dm-border px-3 py-2 font-semibold whitespace-nowrap">
                    {inlineRender(header)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="odd:bg-dm-surface even:bg-dm-base hover:bg-dm-elevated/70">
                  {headers.map((_, column) => (
                    <td key={column} style={{ textAlign: alignments[column] ?? "left" }} className="max-w-[32rem] border-b border-dm-border/70 px-3 py-2 align-top whitespace-normal break-words text-dm-text-2 leading-relaxed">
                      {inlineRender(row[column] ?? "")}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    if (line.match(/^[-*]\s+/)) {
      const items: string[] = [];
      while (i < lines.length && lines[i].match(/^[-*]\s+/)) {
        items.push(lines[i].replace(/^[-*]\s+/, ""));
        i++;
      }
      nodes.push(
        <ul key={key++} className="my-2 space-y-1 pl-4">
          {items.map((item, idx) => (
            <li
              key={idx}
              className="flex items-start gap-2 text-dm-text-2 text-sm leading-relaxed"
            >
              <span className="mt-1.5 h-1.5 w-1.5 rounded-full bg-dm-text-3 flex-shrink-0" />
              <span>{inlineRender(item)}</span>
            </li>
          ))}
        </ul>,
      );
      continue;
    }

    if (line.match(/^\d+\.\s+/)) {
      const items: string[] = [];
      while (i < lines.length && lines[i].match(/^\d+\.\s+/)) {
        items.push(lines[i].replace(/^\d+\.\s+/, ""));
        i++;
      }
      nodes.push(
        <ol
          key={key++}
          className="my-2 space-y-1 pl-4 list-decimal list-inside"
        >
          {items.map((item, idx) => (
            <li
              key={idx}
              className="text-dm-text-2 text-sm leading-relaxed marker:text-dm-text-3"
            >
              {inlineRender(item)}
            </li>
          ))}
        </ol>,
      );
      continue;
    }

    if (line.match(/^---+$/)) {
      nodes.push(<hr key={key++} className="my-3 border-dm-border" />);
      i++;
      continue;
    }
    if (line.trim() === "") {
      i++;
      continue;
    }

    nodes.push(
      <p
        key={key++}
        className="text-dm-text-2 text-sm leading-[1.8] mb-2 last:mb-0"
      >
        {inlineRender(line)}
      </p>,
    );
    i++;
  }

  return nodes;
}

/* ─── Streaming text ───────────────────────────────────────── */
const TYPEWRITER_CHARS_PER_TICK = 6;
const TYPEWRITER_TICK_MS = 16;

/** Queue RAG deltas and render the accumulated text with the markdown renderer. */
export function StreamingAnswerText({
  text,
  streamingDone,
  onDrained,
  onInlineCiteClick,
}: {
  text: string;
  streamingDone: boolean;
  onDrained: () => void;
  onInlineCiteClick: (raw: string) => void;
}) {
  const [displayed, setDisplayed] = useState("");
  const previousTextRef = useRef("");
  const pendingRef = useRef("");
  const timerRef = useRef<number | null>(null);
  const streamingDoneRef = useRef(streamingDone);
  const onDrainedRef = useRef(onDrained);
  streamingDoneRef.current = streamingDone;
  onDrainedRef.current = onDrained;

  const stopTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const startTimer = useCallback(() => {
    if (timerRef.current !== null) return;
    timerRef.current = window.setInterval(() => {
      if (!pendingRef.current) {
        stopTimer();
        if (streamingDoneRef.current) onDrainedRef.current();
        return;
      }

      const next = pendingRef.current.slice(0, TYPEWRITER_CHARS_PER_TICK);
      pendingRef.current = pendingRef.current.slice(next.length);
      setDisplayed((current) => current + next);

      if (!pendingRef.current) {
        stopTimer();
        if (streamingDoneRef.current) onDrainedRef.current();
      }
    }, TYPEWRITER_TICK_MS);
  }, [stopTimer]);

  useEffect(() => {
    const previous = previousTextRef.current;
    if (text.startsWith(previous)) {
      const delta = text.slice(previous.length);
      if (delta) {
        pendingRef.current += delta;
        startTimer();
      }
    } else {
      // Defensive reset if a retry replaces the active answer in place.
      stopTimer();
      pendingRef.current = text;
      setDisplayed("");
      if (text) startTimer();
    }
    previousTextRef.current = text;
  }, [startTimer, stopTimer, text]);

  useEffect(() => {
    if (streamingDone && !pendingRef.current) onDrainedRef.current();
  }, [streamingDone]);

  useEffect(() => () => stopTimer(), [stopTimer]);

  return <>{renderMarkdown(displayed, onInlineCiteClick)}</>;
}
