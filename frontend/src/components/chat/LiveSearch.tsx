"use client";

import { useSearchScene } from "@/hooks/useSearchScene";
import { countFiles, countSteps, resultText, stepName, stepTarget, stepTitle } from "@/lib/agentText";
import { sourceFiles } from "@/lib/sources";
import type { AgentStep, ChatMessage } from "@/lib/types";
import { SearchStage } from "./SearchStage";

/** Closes smoothly. The closed content stays in the page, but nobody can reach it. */
function Fold({ open, className = "", children }: { open: boolean; className?: string; children: React.ReactNode }) {
  return (
    <div
      inert={!open}
      className={`grid transition-[grid-template-rows,margin] duration-300 ease-out ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"} ${className}`}
    >
      <div className="min-h-0 min-w-0 overflow-hidden">{children}</div>
    </div>
  );
}

function Trail({ steps }: { steps: AgentStep[] }) {
  return (
    <ol aria-label="Finished steps" className="flex flex-wrap items-center gap-x-2.5 gap-y-1 pt-4 text-sm text-dm-text-2">
      {steps.map((step, index) => (
        <li key={step.number} className="flex min-w-0 max-w-full animate-fade-in items-center gap-2.5">
          <span className="min-w-0 [overflow-wrap:anywhere]">
            {stepName(step.action)} <span className="font-mono text-[13px] text-dm-text-1">{stepTarget(step)}</span>
          </span>
          {index < steps.length - 1 && <span aria-hidden="true" className="h-px w-[22px] flex-shrink-0 bg-dm-control" />}
        </li>
      ))}
    </ol>
  );
}

/** What the search is doing, until the answer is complete. */
export function LiveSearch({ answer }: { answer: ChatMessage }) {
  const scene = useSearchScene(answer);
  const steps = answer.agent_steps ?? [];
  // The sources are drawn only when no steps led to them.
  const sources = steps.length === 0 ? sourceFiles(answer.contexts ?? []) : [];
  const current = scene.open && scene.step >= 0 ? steps[scene.step] : null;
  const finished = scene.open ? steps.slice(0, Math.max(0, scene.step)) : steps;

  let title = "Searching the code";
  let result = "";
  if (current) {
    title = stepTitle(current.action);
    result = resultText(current);
  } else if (!scene.open) {
    title = "Writing the answer";
    if (steps.length > 0) result = countSteps(steps.length);
  } else if (sources.length > 0) {
    title = "Writing the answer";
    result = `Found in ${countFiles(sources.length)}`;
  }
  // The passing beam already shows that work goes on.
  const resting = scene.open && (scene.stage >= 0 || sources.length > 0);

  return (
    // Without steps nothing stays, not even the gap below.
    <Fold open={scene.open || steps.length > 0} className={scene.open || steps.length > 0 ? "" : "-mb-[22px]"}>
      <div role="status" className="flex items-baseline gap-2.5">
        <span className="flex-shrink-0 text-[17px] font-semibold">{title}</span>
        {current && (
          <span title={current.detail} className="min-w-0 truncate font-mono text-[14.5px] text-dm-accent">{stepTarget(current)}</span>
        )}
        <span className="ml-auto flex-shrink-0 pl-2 text-[15px] text-dm-text-2">{result}</span>
        {resting && <span aria-hidden="true" className="h-[7px] w-[7px] flex-shrink-0 animate-pulse-soft self-center rounded-full bg-dm-teal" />}
      </div>
      <Fold open={scene.open}>
        <div className="pt-3.5">
          <SearchStage step={scene.stage >= 0 ? steps[scene.stage] : null} sources={sources} />
        </div>
      </Fold>
      {finished.length > 0 && <Trail steps={finished} />}
    </Fold>
  );
}
