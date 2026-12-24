"use client";

import { useEffect, useState } from "react";
import { useSearchScene } from "@/hooks/useSearchScene";
import { countSteps } from "@/lib/agentText";
import type { ChatMessage, CityFile } from "@/lib/types";
import { SearchStage } from "./SearchStage";
import { SearchTitle } from "./SearchTitle";
import { StepRows } from "./StepRows";

/** The block is gone this long after the first text. Its transition is a little shorter. */
const FOLD_MS = 600;

/** Closes smoothly. The closed content stays in the page, but nobody can reach it. */
function Fold({ open, className, children }: { open: boolean; className: string; children: React.ReactNode }) {
  return (
    <div
      inert={!open}
      className={`grid ease-out ${className} ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}
    >
      <div className="min-h-0 min-w-0 overflow-hidden">{children}</div>
    </div>
  );
}

/** What is left of the animation: the stack of cards, from which the citations fly into the answer. */
function CardStack({ ref }: { ref: React.Ref<SVGSVGElement> }) {
  return (
    <svg ref={ref} aria-hidden="true" viewBox="0 0 22 22" className="h-[22px] w-[22px] flex-shrink-0 fill-[#15202e] stroke-dm-accent">
      <rect x="7.5" y="2.5" width="12" height="8" rx="2" strokeOpacity=".4" />
      <rect x="5" y="6" width="13.5" height="9" rx="2" strokeOpacity=".65" />
      <rect x="2.5" y="9.5" width="15" height="10" rx="2" />
      <path d="M5.5 13h6M5.5 16h8.5" strokeLinecap="round" />
    </svg>
  );
}

interface Props {
  answer: ChatMessage;
  city: CityFile[] | null;
  stackRef: React.Ref<SVGSVGElement>;
}

/** The search of one answer: its animation while it runs, and one quiet line about it from the first text on. */
export function LiveSearch({ answer, city, stackRef }: Props) {
  const scene = useSearchScene(answer);
  const [showSteps, setShowSteps] = useState(false);
  /** The block has folded away, or the answer was finished from the start. */
  const [folded, setFolded] = useState(!answer.streaming);

  useEffect(() => {
    if (scene.open) return;
    const timer = setTimeout(() => setFolded(true), FOLD_MS);
    return () => clearTimeout(timer);
  }, [scene.open]);

  const steps = answer.agent_steps ?? [];
  const finished = scene.open ? steps.slice(0, Math.max(0, scene.step)) : steps;
  const result = answer.agent_result;
  // After a reload only the number of steps is known.
  const count = result?.steps ?? answer.step_count ?? steps.length;
  // Without a result or a saved count, the answer was stopped or failed while the agent was at work.
  const complete = result !== undefined || !!answer.step_count;

  let line = "";
  if (count > 0) {
    line = `${complete ? "Followed the code in" : "Stopped after"} ${countSteps(count)}`;
    if (result) line += `, ${Math.max(1, Math.round(result.seconds))} s`;
  } else if (answer.role === "assistant" && answer.contexts?.length) {
    const pieces = answer.contexts.length;
    line = `Searched ${pieces} ${pieces === 1 ? "piece" : "pieces"} of code`;
  }
  if (folded && !line) return null;

  let margin = "";
  if (!scene.open) {
    // Without a line nothing stays, not even the gap below.
    margin = line ? "-mb-1 -mt-2.5" : "-mb-[18px]";
  }

  return (
    <section aria-label="Search" className={`transition-[margin] duration-500 ease-out ${margin}`}>
      {!scene.open && line && (
        <div className="flex min-h-11 flex-wrap items-center gap-x-2.5 text-[13.5px] text-dm-text-3 lg:min-h-7">
          <CardStack ref={stackRef} />
          <span>{line}</span>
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
      <Fold open={scene.open || showSteps} className="transition-[grid-template-rows] duration-300">
        {finished.length > 0 && <StepRows steps={finished} />}
      </Fold>
      {!folded && (
        <Fold open={scene.open} className={`transition-[grid-template-rows,opacity] duration-500 ${scene.open ? "" : "opacity-0"}`}>
          <div className={finished.length > 0 ? "pt-3.5" : "pt-2.5"}>
            <div className="overflow-hidden rounded-xl border border-dm-border-strong bg-dm-panel">
              <SearchTitle answer={answer} scene={scene} />
              <SearchStage answer={answer} scene={scene} city={city} />
            </div>
          </div>
        </Fold>
      )}
    </section>
  );
}
