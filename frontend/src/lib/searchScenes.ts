import type { ChatMessage, PreviewLine } from "./types";

/** A scene stays on the screen for at least this long while other steps wait. */
export const SCENE_MS = 1200;

export interface Scene {
  /** Index of the step in the title row; -1 before the first step. */
  step: number;
  /** Index of the step drawn on the stage; -1 for the waiting picture. */
  stage: number;
  /** False when the answer has text or has ended: the stage closes. */
  open: boolean;
  /** Milliseconds until the next step can be shown, or null when none waits. */
  wait: number | null;
}

/** What the live view shows now. shown is the step on the screen and shownMs the time it has been there. */
export function chooseScene(
  answer: Pick<ChatMessage, "agent_steps" | "content" | "streaming">,
  shown: number,
  shownMs: number,
): Scene {
  const steps = answer.agent_steps ?? [];
  // A step without a preview keeps the picture of the step before it.
  let stage = shown;
  while (stage >= 0 && !steps[stage]?.preview?.length) stage--;

  if (!answer.streaming || answer.content) return { step: shown, stage, open: false, wait: null };
  if (shown >= steps.length - 1) return { step: shown, stage, open: true, wait: null };
  const wait = shown < 0 ? 0 : Math.max(0, SCENE_MS - shownMs);
  return { step: shown, stage, open: true, wait };
}

function indentOf(text: string): number {
  return text.length - text.trimStart().length;
}

/** The code of a preview without the indentation that all its lines share. */
export function alignCode(preview: PreviewLine[]): string[] {
  const texts = preview.map((line) => line.text.replaceAll("\t", "    "));
  const rest = texts.slice(1).filter((text) => text.trim() !== "");
  if (rest.length === 0) return texts.map((text) => text.trimStart());

  const smallest = Math.min(...rest.map(indentOf));
  let cut = Math.min(smallest, indentOf(texts[0]));
  if (indentOf(texts[0]) === 0) {
    // The first line of a method comes without its indentation, the other lines keep theirs.
    // A decorator or a closing bracket shows how deep the method is; if not, its body moves to 4.
    const sameDepth = texts[0].startsWith("@") || rest.some((text) => indentOf(text) === smallest && /^\s*[)\]}]/.test(text));
    cut = sameDepth ? smallest : Math.max(0, smallest - 4);
  }
  return texts.map((text) => text.slice(Math.min(cut, indentOf(text))));
}
