import { countFiles, resultText, stepTarget, stepTitle } from "@/lib/agentText";
import type { Scene } from "@/lib/searchScenes";
import { sourceFiles } from "@/lib/sources";
import type { ChatMessage } from "@/lib/types";

/** The top row of the search block: title, target and result of the scene on the screen. */
export function SearchTitle({ answer, scene }: { answer: ChatMessage; scene: Scene }) {
  const steps = answer.agent_steps ?? [];
  const files = steps.length === 0 ? sourceFiles(answer.contexts ?? []) : [];
  const current = scene.step >= 0 ? steps[scene.step] : null;

  let title = "Searching the code";
  let result = "";
  if (current) {
    title = stepTitle(current.action);
    result = resultText(current);
  } else if (files.length > 0) {
    title = "Writing the answer";
    result = countFiles(files.length);
  }
  // The passing beam already shows that work goes on.
  const resting = scene.stage >= 0 || files.length > 0;

  return (
    <div role="status" className="flex h-11 items-center gap-2 border-b border-dm-border pl-4 pr-3.5 text-[15px]">
      <span className="flex-shrink-0 font-semibold">{title}</span>
      {current && (
        <span title={current.detail} className="min-w-0 truncate font-mono text-[13.5px] text-dm-accent">{stepTarget(current)}</span>
      )}
      <span className="ml-auto flex-shrink-0 text-[13.5px] text-dm-text-2">{result}</span>
      {resting && <span aria-hidden="true" className="h-[7px] w-[7px] flex-shrink-0 animate-pulse-soft rounded-full bg-dm-accent" />}
    </div>
  );
}
