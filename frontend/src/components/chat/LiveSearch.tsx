"use client";

import { useState } from "react";
import { useSearchScene } from "@/hooks/useSearchScene";
import { countSteps } from "@/lib/agentText";
import type { ChatMessage } from "@/lib/types";
import { SearchStage } from "./SearchStage";
import { SearchTitle } from "./SearchTitle";
import { StepRows } from "./StepRows";

/** Closes smoothly. The closed content stays in the page, but nobody can reach it. */
function Fold({ open, children }: { open: boolean; children: React.ReactNode }) {
  return (
    <div
      inert={!open}
      className={`grid transition-[grid-template-rows] duration-300 ease-out ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}
    >
      <div className="min-h-0 min-w-0 overflow-hidden">{children}</div>
    </div>
  );
}

/** The search of one answer: its steps while it runs, and one quiet line about them from the first text on. */
export function LiveSearch({ answer }: { answer: ChatMessage }) {
  const scene = useSearchScene(answer);
  const [showSteps, setShowSteps] = useState(false);

  const steps = answer.agent_steps ?? [];
  const finished = scene.open ? steps.slice(0, Math.max(0, scene.step)) : steps;
  const result = answer.agent_result;
  // After a reload only the number of steps is known.
  const count = result?.steps ?? answer.step_count ?? steps.length;
  // Without a result or a saved count, the answer was stopped or failed while the agent was at work.
  const complete = result !== undefined || !!answer.step_count;
  if (!answer.streaming && count === 0) return null;

  let margin = "";
  if (!scene.open) {
    // Without steps nothing stays, not even the gap below.
    margin = count > 0 ? "-mb-1 -mt-2.5" : "-mb-[18px]";
  }

  return (
    <section aria-label="Search" className={`transition-[margin] duration-300 ease-out ${margin}`}>
      {!scene.open && count > 0 && (
        <div className="flex flex-wrap items-center gap-x-2.5 text-[13.5px] text-dm-text-3">
          <span>
            {complete ? "Followed the code in" : "Stopped after"} {countSteps(count)}
            {result && `, ${Math.max(1, Math.round(result.seconds))} s`}
          </span>
          {steps.length > 0 && (
            <button
              type="button"
              onClick={() => setShowSteps(!showSteps)}
              aria-expanded={showSteps}
              className="min-h-11 text-dm-code underline decoration-dm-control underline-offset-[3px] transition-colors hover:text-dm-text-1 lg:min-h-7"
            >
              {showSteps ? "Hide steps" : "Show steps"}
            </button>
          )}
        </div>
      )}
      <Fold open={scene.open || showSteps}>
        {finished.length > 0 && <StepRows steps={finished} />}
      </Fold>
      {answer.streaming && (
        <Fold open={scene.open}>
          <div className={finished.length > 0 ? "pt-3.5" : "pt-2.5"}>
            <div className="overflow-hidden rounded-xl border border-dm-border-strong bg-dm-panel">
              <SearchTitle answer={answer} scene={scene} />
              <SearchStage answer={answer} scene={scene} />
            </div>
          </div>
        </Fold>
      )}
    </section>
  );
}
