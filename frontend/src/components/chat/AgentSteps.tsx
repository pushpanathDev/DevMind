"use client";

import { useState } from "react";
import { countSteps, stepName } from "@/lib/agentText";
import { PathText } from "@/components/PathText";
import type { AgentStep, ChatMessage } from "@/lib/types";

function StepRow({ step }: { step: AgentStep }) {
  return (
    <li className="flex flex-wrap items-baseline gap-x-3.5 gap-y-0.5 py-[7px] text-sm">
      <span className="flex-[0_0_66px] text-dm-text-3">{stepName(step.action)}</span>
      <span className="min-w-0 flex-[1_1_240px] font-mono text-[13px] leading-normal [overflow-wrap:anywhere]">
        <PathText text={step.detail} />
      </span>
      {/* A read step finds the lines it asked for: no need to show them twice. */}
      {step.found !== step.detail && (
        <span className="min-w-0 max-w-full text-dm-text-2 [overflow-wrap:anywhere]"><PathText text={step.found} /></span>
      )}
    </li>
  );
}

/** What the agent did for a finished answer. After a reload only the number of steps is known. */
export function AgentSteps({ answer }: { answer: ChatMessage }) {
  const [open, setOpen] = useState(false);
  const steps = answer.agent_steps ?? [];
  const result = answer.agent_result;
  const count = result?.steps ?? answer.step_count ?? steps.length;
  if (count === 0) return null;

  // Without a result or a saved count, the answer was stopped or failed while the agent was at work.
  const complete = result !== undefined || !!answer.step_count;

  return (
    <section aria-label="Agent steps" className="-my-2.5 text-sm text-dm-text-2">
      <div className="flex flex-wrap items-center gap-x-4">
        <span>{complete ? "Followed the code in" : "Stopped after"} {countSteps(count)}</span>
        {result && <span className="text-dm-text-3">{result.seconds.toFixed(1)} s</span>}
        {steps.length > 0 && (
          <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="min-h-11 font-semibold transition-colors hover:text-dm-text-1">
            {open ? "Hide steps" : "Show steps"}
          </button>
        )}
      </div>
      {open && (
        <ol className="flex animate-fade-in flex-col text-dm-text-1">
          {steps.map((step) => <StepRow key={step.number} step={step} />)}
        </ol>
      )}
    </section>
  );
}
