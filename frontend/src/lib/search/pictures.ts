import { alignCode, type CodePart, colorCode } from "../codeColors";
import type { PictureKind } from "../searchScenes";
import { numberLines, pieceTitle, symbolName } from "../sources";
import type { AgentStep, ContextChunk, SceneFile, ScenePiece, StepScene } from "../types";

/** One line of code on a card. The number is null when its place in the file is not known. */
export interface CodeRow {
  number: number | null;
  text: string;
  parts: CodePart[];
}

/** A piece of code that comes out of its building. */
export interface Piece {
  /** The same piece has the same key in every step. */
  key: string;
  file: string;
  name: string;
  start: number;
  end: number;
  /** The line that calls the function, for a caller. */
  call: number | null;
  rows: CodeRow[];
}

/** What a picture shows. */
export interface Picture {
  kind: PictureKind;
  /** Exact matches, most matches first. */
  matches: SceneFile[];
  /** The first piece is in front. */
  pieces: Piece[];
  /** The pieces behind the first one call it. If not, they are called by it. */
  callers: boolean;
}

/** The names that colorCode knows, by file ending. Other files keep one colour. */
const LANGUAGES: Record<string, string> = {
  py: "python", pyi: "python", js: "javascript", jsx: "javascript", mjs: "javascript", cjs: "javascript",
  ts: "typescript", tsx: "tsx", java: "java", c: "c", h: "c", cpp: "cpp", cc: "cpp", hpp: "cpp", cs: "c_sharp",
  go: "go", rs: "rust", kt: "kotlin", swift: "swift", scala: "scala", php: "php", json: "json",
  css: "css", scss: "scss", less: "less", sass: "sass", rb: "ruby", yml: "yaml", yaml: "yaml", toml: "toml",
};

function toPiece(piece: ScenePiece, code: [number | null, string][], call: number | null): Piece {
  const texts: string[] = [];
  for (const [, text] of code) texts.push(text);
  const aligned = alignCode(texts);
  const colored = colorCode(aligned, LANGUAGES[piece.file.split(".").pop() ?? ""] ?? "");
  const rows: CodeRow[] = [];
  for (let i = 0; i < code.length; i++) rows.push({ number: code[i][0], text: aligned[i], parts: colored[i] });
  return {
    key: `${piece.file}:${piece.start}-${piece.end}`,
    file: piece.file,
    name: pieceTitle(piece.name, piece.file),
    start: piece.start,
    end: piece.end,
    call,
    rows,
  };
}

/**
 * A scene from the lines of the preview. It is used when the backend could not build the scene,
 * and for exact matches in files without a building.
 */
function sceneFromPreview({ action, detail, preview = [] }: AgentStep): StepScene {
  const files: SceneFile[] = [];
  const pieces: ScenePiece[] = [];
  if (preview.length === 0) return { files, pieces };

  if (action === "find_symbol" || action === "read_lines") {
    const code: [number, string][] = [];
    for (const { line, text } of preview) {
      if (line !== null) code.push([line, text]);
    }
    const start = code[0]?.[0] ?? 1;
    const end = code[code.length - 1]?.[0] ?? start;
    const name = action === "find_symbol" ? detail : "";
    return { files, pieces: [{ file: preview[0].file, start, end, name, line: null, code }] };
  }

  if (action === "search") {
    for (const { file, line, text } of preview) {
      const start = line ?? 1;
      files.push({ file, lines: [start] });
      pieces.push({ file, start, end: start, name: "", line: null, code: [[start, text]] });
    }
    return { files, pieces };
  }

  // The calls of a function are in its own file. Where a function with callers is defined is not known here.
  const ownFile = action === "callees_of" ? preview[0].file : "";
  pieces.push({ file: ownFile, start: 1, end: 1, name: detail, line: null, code: [] });
  for (const { file, line, text } of preview) {
    const start = line ?? 1;
    pieces.push({ file, start, end: start, name: text, line: null, code: [] });
  }
  return { files, pieces };
}

/** Turns a step, or the sources of a quick answer, into what the player draws. */
export function readPicture(kind: PictureKind, step: AgentStep | null, contexts: ContextChunk[]): Picture {
  const pieces: Piece[] = [];
  if (!step) {
    for (const chunk of contexts) {
      const code: [number | null, string][] = [];
      for (const { number, text } of numberLines(chunk)) code.push([number, text]);
      const piece = {
        file: chunk.file, start: chunk.start_line, end: chunk.end_line, name: symbolName(chunk), line: null, code: [],
      };
      pieces.push(toPiece(piece, code, null));
    }
    return { kind, matches: [], pieces, callers: false };
  }

  let { scene } = step;
  if (!scene || (scene.files.length === 0 && scene.pieces.length === 0)) scene = sceneFromPreview(step);
  const callers = step.action === "callers_of";
  // Without an exact match only code with a similar meaning was found.
  const exact = !step.found.startsWith("0 ");
  const matches: SceneFile[] = [];
  for (const file of scene.files) {
    if (exact && file.lines.length > 0) matches.push(file);
  }
  matches.sort((a, b) => b.lines.length - a.lines.length);
  // Exact matches come without code. A file without a building shows the line of the preview on its card.
  const found = matches.length > 0 && scene.pieces.length === 0 ? sceneFromPreview(step).pieces : scene.pieces;
  for (const piece of found) pieces.push(toPiece(piece, piece.code, callers ? piece.line : null));
  return { kind, matches, pieces, callers };
}
