import type { AgentResult, AgentStep } from "./types";

const STEP_NAMES: Record<string, string> = {
  search: "Search",
  find_symbol: "Open",
  callers_of: "Callers",
  callees_of: "Calls",
  read_lines: "Read",
};

export function stepName(action: string): string {
  return STEP_NAMES[action] ?? action;
}

export function countSteps(count: number): string {
  return count === 1 ? "1 step" : `${count} steps`;
}

export function countFiles(count: number): string {
  return count === 1 ? "1 file" : `${count} files`;
}

const STEP_TITLES: Record<string, string> = {
  search: "Searching for",
  find_symbol: "Opening",
  callers_of: "Finding who calls",
  callees_of: "Following calls from",
  read_lines: "Reading",
};

/** The step while it is on the screen. */
export function stepTitle(action: string): string {
  return STEP_TITLES[action] ?? action;
}

/** What a step looked at: "timeout", or "adapters.py:681-687" without the folders. */
export function stepTarget(step: AgentStep): string {
  if (step.action !== "read_lines") return step.detail;
  return step.detail.split("/").pop() ?? step.detail;
}

/** A finished step can be opened only when it has something to show. */
export function hasPreview(step: AgentStep): boolean {
  return step.preview !== undefined && step.preview.length > 0;
}

/** The backend sends at most this many preview lines, so a full preview can stand for more. */
const FULL_PREVIEW = 7;

const NOTHING_FOUND: Record<string, string> = {
  search: "No matches",
  callers_of: "No callers found",
  callees_of: "No calls found",
};

/** The scene of a search holds at most this many files and this many line numbers of one file (see tools.py). */
const SCENE_FILES = 40;
const SCENE_FILE_LINES = 60;

/** "127 matches in 15 files" from the scene of an exact search, or null without one. */
function exactMatchText(step: AgentStep): string | null {
  const files = step.scene?.files ?? [];
  if (files.length === 0) return null;
  let matches = 0;
  let fileFull = false;
  for (const item of files) {
    matches += item.lines.length;
    if (item.lines.length >= SCENE_FILE_LINES) fileFull = true;
  }
  const manyFiles = files.length >= SCENE_FILES;
  const matchWord = matches === 1 ? "match" : "matches";
  const fileWord = files.length === 1 ? "file" : "files";
  const matchCount = manyFiles || fileFull ? `${matches} or more` : `${matches}`;
  const fileCount = manyFiles ? `${files.length} or more` : `${files.length}`;
  return `${matchCount} ${matchWord} in ${fileCount} ${fileWord}`;
}

/** The result of a step in a few words. */
export function resultText(step: AgentStep): string {
  if (!step.preview) return step.found;
  const count = step.preview.length;
  if (count === 0) {
    if (step.found === "Already checked") return step.found;
    return NOTHING_FOUND[step.action] ?? "Not found";
  }
  const shown = count < FULL_PREVIEW ? `${count}` : `${count} or more`;
  switch (step.action) {
    case "search": {
      const exact = exactMatchText(step);
      if (exact) return exact;
      const files = `${shown} ${count === 1 ? "file" : "files"}`;
      // Without an exact match the preview holds the code that is closest in meaning.
      return step.found.startsWith("0 ") ? `Similar code in ${files}` : files;
    }
    case "callers_of":
      return `${shown} ${count === 1 ? "caller" : "callers"}`;
    case "callees_of":
      return `${shown} ${count === 1 ? "call" : "calls"}`;
    case "read_lines": {
      // The backend can read fewer lines than the step asked for.
      const range = step.found.match(/:(\d+)-(\d+)$/);
      if (!range) return step.found;
      return range[1] === range[2] ? `Line ${range[1]}` : `Lines ${range[1]} to ${range[2]}`;
    }
    default:
      return step.preview[0].file.split("/").pop() ?? step.found;
  }
}

/** Why the answer uses only the normal search, or null when the agent changed the sources. */
export function fallbackText(result: AgentResult): string | null {
  if (!result.fallback) return null;
  if (result.stopped === "busy") {
    return "Another agent question was running, so this is a quick answer.";
  }
  if (result.stopped === "rate_limited" || result.stopped === "model_error") {
    return "The agent had to stop early, so this answer uses the normal search.";
  }
  return "The agent checked the code and kept the first search results.";
}

/** Both agent limits of the backend end with this sentence (see check_agent_limits). */
export function isAgentLimit(message: string): boolean {
  return message.endsWith("Normal mode still works.");
}
