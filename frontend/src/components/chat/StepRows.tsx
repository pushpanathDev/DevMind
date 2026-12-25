"use client";

import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { hasPreview, resultText, stepName, stepTarget } from "@/lib/agentText";
import { alignCode } from "@/lib/codeColors";
import { fileName } from "@/lib/sources";
import type { AgentStep, PreviewLine } from "@/lib/types";

const ROW_CLASS = "flex min-h-[38px] w-full items-center gap-[9px] pl-3 pr-3.5 text-left text-sm";

const BAR_WIDTHS = [75, 56, 89, 41, 67, 82, 48];
const BARS = [0, 1, 2, 3, 4];

/** Small file cards. One line was found per file, and it is lit. */
function FileCards({ files }: { files: string[] }) {
  return (
    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
      {files.map((file, index) => (
        <div key={index} className="flex h-[88px] min-w-0 flex-col justify-between rounded-[10px] bg-dm-elevated px-3 pb-3 pt-2">
          <p title={file} className="h-4 flex-shrink-0 truncate font-mono text-xs leading-4">{fileName(file)}</p>
          {BARS.map((bar) => (
            <div
              key={bar}
              style={{ width: `${BAR_WIDTHS[(index * 2 + bar) % BAR_WIDTHS.length]}%` }}
              className={`h-[5px] rounded-full ${bar === (index * 2 + 1) % BARS.length ? "bg-dm-accent" : "bg-dm-raised"}`}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

/** Numbered code. The first line of a definition is lit. */
function CodeLines({ preview, firstLit }: { preview: PreviewLine[]; firstLit: boolean }) {
  const texts = alignCode(preview.map((line) => line.text));
  return (
    <div className="w-max min-w-full font-mono text-[13.5px] leading-[26px]">
      {preview.map((line, index) => (
        <div key={index} className={`flex h-[26px] gap-[18px] pr-3 ${firstLit && index === 0 ? "rounded bg-dm-accent/[.15]" : ""}`}>
          <span className="w-[42px] flex-shrink-0 text-right text-dm-text-3">{line.line}</span>
          <span className="whitespace-pre">{texts[index]}</span>
        </div>
      ))}
    </div>
  );
}

const CALL_CARD = "flex min-w-0 flex-col justify-center rounded-[10px] px-3 sm:px-4 font-mono";

/** The function and its callers (on its left) or the functions it calls (on its right). */
function CallMap({ step, calls }: { step: AgentStep; calls: PreviewLine[] }) {
  const callers = step.action === "callers_of";
  const crowded = calls.length > 2;
  const cardHeight = crowded ? 50 : 60;
  const gap = crowded ? 8 : 25;
  const height = calls.length * cardHeight + (calls.length - 1) * gap;
  const middle = height / 2;

  return (
    <div className="flex h-full items-center">
      <div className={`flex min-w-0 flex-[45_45_0%] flex-col ${callers ? "" : "order-3"}`} style={{ gap }}>
        {calls.map((call, index) => (
          <div key={index} title={call.text || undefined} style={{ height: cardHeight }} className={`${CALL_CARD} bg-dm-elevated`}>
            <span className="truncate text-sm leading-5">{call.text || fileName(call.file)}</span>
            <span className="truncate text-xs leading-4 text-dm-text-2">{fileName(call.file)}{call.line ? `:${call.line}` : ""}</span>
          </div>
        ))}
      </div>
      <svg aria-hidden="true" viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" fill="none" style={{ height }} className="order-2 min-w-0 flex-[12_12_0%] stroke-dm-accent">
        {calls.map((_, index) => {
          const y = index * (cardHeight + gap) + cardHeight / 2;
          const [from, to] = callers ? [y, middle] : [middle, y];
          return <path key={index} d={`M0 ${from}H50V${to}H100`} strokeWidth="2" vectorEffect="non-scaling-stroke" />;
        })}
      </svg>
      <div className={`h-[60px] flex-[43_43_0%] bg-dm-accent/[.12] text-dm-accent ${CALL_CARD} ${callers ? "order-3" : ""}`}>
        <span title={step.detail} className="truncate text-sm leading-5">{step.detail}</span>
        {/* The calls of a function are in its own file. Where a called function is defined is not known here. */}
        {!callers && <span className="truncate text-xs leading-4 text-dm-text-2">{fileName(calls[0].file)}</span>}
      </div>
    </div>
  );
}

/** Everything a finished step has found: files, callers or code lines. */
function StepPicture({ step }: { step: AgentStep }) {
  const preview = step.preview ?? [];
  let picture = <CodeLines preview={preview} firstLit={step.action !== "read_lines"} />;
  if (step.action === "search") picture = <FileCards files={preview.map((line) => line.file)} />;
  if (step.action === "callers_of" || step.action === "callees_of") picture = <CallMap step={step} calls={preview} />;
  return <div className="overflow-x-auto border-t border-dm-border px-4 py-3.5 max-sm:px-3">{picture}</div>;
}

/** One finished step. It opens when it has a preview. */
function StepRow({ step }: { step: AgentStep }) {
  const [open, setOpen] = useState(false);

  const text = (
    <>
      <span className="flex-shrink-0 text-dm-text-2">{stepName(step.action)}</span>
      <span title={step.detail} className={`min-w-0 font-mono text-[13px] ${open ? "py-2 [overflow-wrap:anywhere]" : "truncate"}`}>
        {stepTarget(step)}
      </span>
      <span className="ml-auto max-w-[50%] flex-shrink-0 truncate text-[13.5px] text-dm-text-3">{resultText(step)}</span>
    </>
  );

  return (
    <li className="animate-fade-in overflow-hidden rounded-[9px] border border-dm-border bg-dm-panel">
      {hasPreview(step) ? (
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          className={`${ROW_CLASS} rounded-[9px] -outline-offset-2 transition-colors hover:bg-dm-elevated`}
        >
          <ChevronRight aria-hidden="true" className={`h-3.5 w-3.5 flex-shrink-0 text-dm-text-3 ${open ? "rotate-90" : ""}`} />
          {text}
        </button>
      ) : (
        <div className={ROW_CLASS}>
          {/* The space of the arrow keeps the names in one column. */}
          <span className="w-3.5 flex-shrink-0" />
          {text}
        </div>
      )}
      {open && <StepPicture step={step} />}
    </li>
  );
}

/** Finished steps: action, target and result. */
export function StepRows({ steps }: { steps: AgentStep[] }) {
  return (
    <ol aria-label="Finished steps" className="flex flex-col gap-1.5 pt-2.5">
      {steps.map((step) => <StepRow key={step.number} step={step} />)}
    </ol>
  );
}
