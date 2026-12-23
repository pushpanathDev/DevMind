"use client";

import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { hasPreview, resultText, stepName, stepTarget } from "@/lib/agentText";
import type { AgentStep } from "@/lib/types";
import { StepPicture } from "./SearchStage";

const ROW_CLASS = "flex min-h-[38px] w-full items-center gap-[9px] pl-3 pr-3.5 text-left text-sm";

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
