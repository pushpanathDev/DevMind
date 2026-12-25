import type { AgentStep, ChatMessage } from "./types";

/** A step stays on the screen for at least this long. */
export const SCENE_MS = 1900;
/** The same while more than one other step waits. */
export const BUSY_MS = 1100;

/** wait: nothing found yet. used: the sources of a quick answer. nothing: a step that found nothing. */
export type PictureKind = "wait" | "search" | "open" | "links" | "read" | "used" | "nothing";

export interface Scene {
  /** Index of the step on the screen; -1 before the first step. */
  step: number;
  picture: PictureKind;
  /** False when the answer has text or has ended: the block closes. */
  open: boolean;
  /** Milliseconds until the next step can be shown, or null when none waits. */
  nextInMs: number | null;
  /** More than one other step waits, so the picture plays faster. */
  busy: boolean;
}

function pictureOf(step: AgentStep): PictureKind {
  const { files = [], pieces = [] } = step.scene ?? {};
  const preview = step.preview ?? [];
  if (files.length === 0 && pieces.length === 0 && preview.length === 0) return "nothing";
  switch (step.action) {
    case "search":
      return "search";
    case "callers_of":
    case "callees_of":
      return "links";
    case "read_lines":
      return "read";
    default:
      return "open";
  }
}

/** What the live view shows now. shown is the step on the screen and shownMs the time it has been there. */
export function chooseScene(
  answer: Pick<ChatMessage, "agent_steps" | "contexts" | "content" | "streaming">,
  shown: number,
  shownMs: number,
): Scene {
  const steps = answer.agent_steps ?? [];
  let picture: PictureKind = "wait";
  if (steps[shown]) picture = pictureOf(steps[shown]);
  else if (steps.length === 0 && answer.contexts?.length) picture = "used";

  // The answer never waits for the pictures.
  if (!answer.streaming || answer.content) return { step: shown, picture, open: false, nextInMs: null, busy: false };

  const waiting = steps.length - 1 - shown;
  const busy = waiting > 1;
  if (waiting <= 0) return { step: shown, picture, open: true, nextInMs: null, busy };
  const nextInMs = shown < 0 ? 0 : Math.max(0, (busy ? BUSY_MS : SCENE_MS) - shownMs);
  return { step: shown, picture, open: true, nextInMs, busy };
}
