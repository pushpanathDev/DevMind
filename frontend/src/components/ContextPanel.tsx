"use client";

import { useEffect, useState } from "react";
import { X, Copy, Check, ChevronDown, ChevronRight, BookOpen } from "lucide-react";
import type { ContextChunk } from "@/lib/types";

interface Props {
  contexts: ContextChunk[];
  onClose: () => void;
  onCitationJump?: (idx: number) => void;
  focusedIndex?: number;
}

function ScoreBar({ score, label }: { score: number; label: string }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className="text-[9px] text-dm-text-3/50 w-10 truncate">{label}</span>
      <div className="flex-1 h-1 bg-dm-border rounded-full overflow-hidden">
        <div className="h-full bg-dm-accent/40 rounded-full transition-all" style={{ width: `${Math.min(100, score * 100).toFixed(0)}%` }} />
      </div>
      <span className="text-[9px] font-mono text-dm-text-3 w-8 text-right">{score.toFixed(2)}</span>
    </div>
  );
}

/* ─── P3.7: Line-highlighted code viewer ───────────────────────────────────── */
function HighlightedCode({ code, startLine }: { code: string; startLine: number }) {
  const lines = code.split("\n");
  return (
    <div className="rounded-md bg-[#0c0c0e] border border-dm-border overflow-auto max-h-56 text-[10px] font-mono leading-relaxed">
      <table className="w-full border-collapse">
        <tbody>
          {lines.map((line, i) => {
            const lineNo = startLine + i;
            return (
              <tr key={i} className="group hover:bg-dm-accent/5 transition-colors">
                <td className="select-none text-right pr-3 pl-2 py-0 text-dm-text-3/30 w-8 border-r border-dm-border/30 group-hover:text-dm-text-3/60">
                  {lineNo}
                </td>
                <td className="pl-3 pr-2 py-0 text-[#c4c4ce] whitespace-pre">
                  {line || " "}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ChunkItem({ chunk, index, onCitationJump, focusedIndex }: { chunk: ContextChunk; index: number; onCitationJump?: (idx: number) => void; focusedIndex?: number }) {
  const [expanded, setExpanded] = useState(index === focusedIndex);
  const [copied, setCopied] = useState(false);
  const fileName = chunk.file.split(/[/\\]/).pop() ?? chunk.file;
  const code = chunk.code ?? "";

  useEffect(() => {
    if (focusedIndex === index) setExpanded(true);
  }, [focusedIndex, index]);

  const copy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="rounded-lg border border-dm-border bg-dm-surface overflow-hidden animate-fade-up" style={{ animationDelay: `${index * 40}ms` }}>
      <div className="w-full flex items-center gap-2 px-3 py-2 hover:bg-dm-elevated/50 transition-colors">
        <button className="flex flex-1 min-w-0 items-center gap-2 text-left" onClick={() => setExpanded(!expanded)}>
          <div className="h-5 w-5 rounded-sm bg-dm-elevated border border-dm-border flex items-center justify-center flex-shrink-0">
            <span className="text-[9px] font-mono font-bold text-dm-text-3">{index + 1}</span>
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-[11px] font-mono font-medium text-dm-text-1 truncate">{fileName}</span>
            </div>
            <span className="text-[9px] text-dm-text-3/50">L{chunk.start_line}–{chunk.end_line} · score {chunk.score.toFixed(2)}</span>
          </div>
          {expanded ? <ChevronDown className="h-3 w-3 text-dm-text-3/40 flex-shrink-0" /> : <ChevronRight className="h-3 w-3 text-dm-text-3/40 flex-shrink-0" />}
        </button>
        <button
          onClick={copy}
          className="inline-flex flex-shrink-0 items-center gap-1 rounded-md border border-dm-border bg-dm-elevated px-1.5 py-1 text-[9px] font-mono text-dm-text-3 hover:text-dm-text-1 hover:border-dm-border-hover transition-colors"
          title="Copy context code"
        >
          {copied ? <Check className="h-3 w-3 text-green-400" /> : <Copy className="h-3 w-3" />}
          <span className="hidden sm:inline">{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>

      {expanded && (
        <div className="px-3 pb-3 border-t border-dm-border">
          <div className="flex items-center justify-between mt-2 mb-1.5">
            <span className="text-[9px] font-mono text-dm-text-3/50 truncate flex-1">{chunk.file}</span>
            <div className="flex items-center gap-1 flex-shrink-0 ml-2">
              {onCitationJump && (
                <button onClick={() => onCitationJump(index)} className="text-[9px] text-dm-accent hover:underline">jump</button>
              )}
              <button onClick={copy} className="p-0.5 text-dm-text-3 hover:text-dm-text-1 transition-colors">
                {copied ? <Check className="h-2.5 w-2.5 text-green-400" /> : <Copy className="h-2.5 w-2.5" />}
              </button>
            </div>
          </div>

          <div className="mb-1.5">
            <ScoreBar score={chunk.score} label="score" />
          </div>

          {/* P3.7: Line-highlighted code block */}
          <HighlightedCode code={code} startLine={chunk.start_line} />

          <button
            onClick={copy}
            className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-dm-border bg-dm-elevated px-2 py-1 text-[10px] font-mono text-dm-text-3 hover:text-dm-text-1 hover:border-dm-border-hover transition-colors"
            title="Copy context code"
          >
            {copied ? <Check className="h-3 w-3 text-green-400" /> : <Copy className="h-3 w-3" />}
            {copied ? "Copied" : "Copy"}
          </button>

        </div>
      )}
    </div>
  );
}

export function ContextPanel({ contexts, onClose, onCitationJump, focusedIndex }: Props) {
  const uniqueFiles = new Set(contexts.map((c) => c.file)).size;

  return (
    <div className="h-full flex flex-col border-l border-dm-border bg-dm-base animate-slide-right">
      <div className="flex items-center justify-between border-b border-dm-border px-3 py-2 flex-shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <BookOpen className="h-3.5 w-3.5 text-dm-text-3 flex-shrink-0" />
          <div className="min-w-0">
            <p className="text-[12px] font-medium text-dm-text-1 truncate">Context</p>
            <p className="text-[9px] text-dm-text-3/50">{contexts.length} chunks · {uniqueFiles} files</p>
          </div>
        </div>
        <button onClick={onClose} className="p-1 rounded-md text-dm-text-3 hover:text-dm-text-1 transition-colors"><X className="h-3.5 w-3.5" /></button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
        {contexts.map((c, i) => (
          <ChunkItem key={`${c.file}-${c.start_line}-${i}`} chunk={c} index={i} onCitationJump={onCitationJump} focusedIndex={focusedIndex} />
        ))}
      </div>
    </div>
  );
}
