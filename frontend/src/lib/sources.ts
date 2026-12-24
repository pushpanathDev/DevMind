import type { ChatMessage, ContextChunk } from "./types";

export interface LineRange {
  start: number;
  end: number;
}

export interface CodeLine {
  /** Null when the line has no known place in the file. */
  number: number | null;
  text: string;
}

export interface Citation {
  path: string;
  lines: LineRange;
}

/** The source whose code is open. lines is null when it was not opened from a citation. */
export interface SourceSelection {
  answerId: string;
  index: number;
  lines: LineRange | null;
}

/** An inner definition that the backend stores as its own chunk (see _PLACEHOLDER_RE in the backend). */
const PLACEHOLDER = /^\s*\.\.\. \[lines \d+-(\d+): .*, indexed separately\]$/;

/** The line that marks a cut inside a chunk. */
const GAP = "...";

/** Give the lines of a stored chunk their numbers in the file. */
export function numberLines(chunk: ContextChunk): CodeLine[] {
  const isAgentChunk = chunk.sources.includes("agent");
  const texts = chunk.code.split("\n");
  // A call-graph chunk ends at end_line, so the lines after its last gap are counted back from there.
  const lastGap = chunk.sources.includes("callgraph") ? texts.lastIndexOf(GAP) : -1;
  const lines: CodeLine[] = [];
  let next = chunk.start_line;
  let known = true;
  for (const [index, text] of texts.entries()) {
    // The lines after a gap are unknown.
    if (text === GAP && (isAgentChunk || lastGap >= 0)) known = false;
    if (lastGap >= 0 && index === lastGap + 1) {
      known = true;
      next = chunk.end_line - (texts.length - 1 - index);
    }
    // A list of methods can follow the last line of a class header.
    if (!known || next > chunk.end_line) {
      lines.push({ number: null, text });
      continue;
    }
    const placeholder = text.match(PLACEHOLDER);
    if (placeholder) {
      lines.push({ number: null, text });
      next = Number(placeholder[1]) + 1;
      continue;
    }
    lines.push({ number: next, text });
    next++;
  }
  return lines;
}

/** The cited lines, or null when the citation covers the whole chunk. */
export function linesToHighlight(chunk: ContextChunk, cited: LineRange | null): LineRange | null {
  if (!cited) return null;
  if (cited.start <= chunk.start_line && cited.end >= chunk.end_line) return null;
  return cited;
}

/** Read "file:10-45", "file:10" (the same as 10-10) or "repo | file:10-45". */
export function parseCitation(raw: string): Citation | null {
  const match = raw.match(/^(?:.*\|)?\s*(.+):(\d+)(?:-(\d+))?$/);
  if (!match) return null;
  const start = Number(match[2]);
  return { path: match[1].trim(), lines: { start, end: match[3] ? Number(match[3]) : start } };
}

/** The source a citation points to: the smallest one that holds its lines, or the one that shares most. */
export function findSource(contexts: ContextChunk[], citation: Citation): number {
  let best = -1;
  let bestShared = 0;
  let bestSize = 0;
  contexts.forEach((chunk, index) => {
    const sameFile = chunk.file === citation.path || chunk.file.endsWith(`/${citation.path}`);
    if (!sameFile) return;
    const first = Math.max(chunk.start_line, citation.lines.start);
    const last = Math.min(chunk.end_line, citation.lines.end);
    const shared = last - first + 1;
    const size = chunk.end_line - chunk.start_line;
    if (shared <= 0) return;
    if (shared > bestShared || (shared === bestShared && size < bestSize)) {
      best = index;
      bestShared = shared;
      bestSize = size;
    }
  });
  return best;
}

/** Inline code, which can hold brackets of its own, or [file:10-45]. */
const CODE_OR_CITATION = /`[^`]+`|\[([^\]\n]+?:\d+(?:-\d+)?)\]/g;

/** The first citation in the text that has a source, else the first source. Null without sources. */
export function firstSource(answer: ChatMessage): SourceSelection | null {
  const contexts = answer.contexts ?? [];
  if (contexts.length === 0) return null;
  for (const match of answer.content.matchAll(CODE_OR_CITATION)) {
    const citation = match[1] ? parseCitation(match[1]) : null;
    if (!citation) continue;
    const index = findSource(contexts, citation);
    if (index >= 0) return { answerId: answer.id, index, lines: citation.lines };
  }
  return { answerId: answer.id, index: 0, lines: null };
}

/** What the right side shows. */
export type SideView =
  | { kind: "files" }
  /** contexts are the sources of the answer. A retry empties the answer while its code is still shown. */
  | { kind: "code"; source: SourceSelection; contexts: ContextChunk[] };

/** What the reader opened, and whether the right side had its own column then. */
export interface SidePick {
  view: SideView;
  wide: boolean;
}

/**
 * The view of the right side, or null when a small screen shows none.
 * answer is the latest one. before is what was shown when its question was asked.
 */
export function chooseSideView(
  answer: ChatMessage | null,
  pick: SidePick | null,
  before: SideView,
  wide: boolean,
): SideView | null {
  // A pick from the other layout does not count: a smaller window must not open a panel by itself.
  if (pick && pick.wide === wide) return pick.view;
  if (!wide) return null;
  if (answer?.role === "assistant" && answer.content) {
    const source = firstSource(answer);
    if (source) return { kind: "code", source, contexts: answer.contexts ?? [] };
  }
  return before;
}

/** How a source was found, in plain words. */
export function foundBy(sources: string[]): string {
  if (sources.includes("symbol")) return "Named in the question";
  if (sources.includes("agent")) return "Found by the agent";
  for (const linked of ["graph", "callgraph", "stitched"]) {
    if (sources.includes(linked)) return "Linked by a call";
  }
  return "Found by search";
}

/** The symbol without the line range that parts of long functions carry: "run:10-60". */
export function symbolName(chunk: ContextChunk): string {
  return chunk.symbol.replace(/:\d+-\d+$/, "");
}

/** The files of the sources, each one once. */
export function sourceFiles(contexts: ContextChunk[]): string[] {
  const files = new Set<string>();
  for (const chunk of contexts) files.add(chunk.file);
  return Array.from(files);
}

/** "3 files used": two places in one file count once. */
export function filesUsed(contexts: ContextChunk[]): string {
  const count = sourceFiles(contexts).length;
  return count === 1 ? "1 file used" : `${count} files used`;
}

const MATCH_WORDS: Record<string, string> = { High: "Strong", Medium: "Fair", Low: "Weak" };

/** How well the found code matches the question, from the confidence label of the backend. */
export function matchText(label: string): string {
  return `${MATCH_WORDS[label] ?? "Weak"} match with the code`;
}

export function fileName(path: string): string {
  return path.split("/").pop() ?? path;
}

/** The title of a piece of code: its name, or the file name when it has none, is "<module>" or only "L1-60". */
export function pieceTitle(name: string, path: string): string {
  if (!name || name === "<module>" || /^L\d+-\d+$/.test(name)) return fileName(path);
  return name;
}

/** "20-78", or "20" for a single line. */
export function lineLabel(start: number, end: number): string {
  return start === end ? `${start}` : `${start}-${end}`;
}

/** A link to these lines at the indexed commit, or null when the commit is not known. */
export function githubLink(
  gitUrl: string,
  commit: string | null | undefined,
  path: string,
  lines: LineRange,
): string | null {
  if (!commit) return null;
  const repoUrl = gitUrl.replace(/\/+$/, "").replace(/\.git$/, "");
  const encodedPath = path.split("/").map(encodeURIComponent).join("/");
  const anchor = lines.start === lines.end ? `L${lines.start}` : `L${lines.start}-L${lines.end}`;
  return `${repoUrl}/blob/${commit}/${encodedPath}#${anchor}`;
}
