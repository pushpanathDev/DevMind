import { hierarchy, treemap, treemapSquarify } from "d3-hierarchy";
import type { FilmData } from "../types";
import { filmParts } from "./schedule";

export type Vector = [number, number, number];

/** One non-empty line of code: one mark of the film. */
export interface Line {
  index: number;
  file: CodeFile;
  row: number;
  indent: number;
  length: number;
  piece: Piece | null;
  /** Its place among the lines of its file and of its piece. */
  indexInFile: number;
  indexInPiece: number;
}

export interface CodeFile {
  index: number;
  name: string;
  /** All lines, and the ones that are not empty. */
  rows: number;
  filled: number;
  pieces: Piece[];
  /** Its plot on the ground and the height of its building. */
  x0: number;
  x1: number;
  z0: number;
  z1: number;
  height: number;
  /** How far its building has risen, and if it is still dark. */
  up: number;
  dim: boolean;
}

/** A function or class. */
export interface Piece {
  index: number;
  file: CodeFile;
  firstRow: number;
  name: string;
  isClass: boolean;
  group: number;
  /** Its direction by meaning and its place on the globe; null until they are known. */
  direction: Vector | null;
  place: Vector | null;
  lines: Line[];
  indent: number;
  /** Its card on the sheet: the middle, when it leaves its building, and how far it is. */
  cardX: number;
  cardY: number;
  leaves: number;
  arrived: number;
  /** Its first place on the ball and the length of its arrow. */
  start: Vector;
  reach: number;
  /** Where its dots are on the screen now, how far away, and their colour. */
  px: number;
  py: number;
  depth: number;
  color: number;
}

/** One folder or file on the plan. */
interface Plot {
  name: string;
  depth: number;
  isFile: boolean;
  x0: number;
  x1: number;
  z0: number;
  z1: number;
}

export interface FilmRepo {
  files: CodeFile[];
  pieces: Piece[];
  lines: Line[];
  plots: Plot[];
  /** Caller, called piece, times. */
  calls: number[][];
  /** Neighbours by meaning, drawn as a net over the globe. */
  net: number[][];
  /** Examples: a piece and the pieces most like it, each with its likeness. */
  near: [number, [number, number][]][];
  /** Examples of pieces that call others. */
  chain: number[];
  /** The pieces know where they point. */
  hasDirections: boolean;
}

interface TreeNode {
  name: string;
  children: Map<string, TreeNode>;
  file: CodeFile | null;
}

/** Gives every file its plot on the ground, and returns the plots of all folders and files. */
function planGround(files: CodeFile[], paths: string[]): Plot[] {
  const root: TreeNode = { name: "", children: new Map(), file: null };
  for (const file of files) {
    let node = root;
    const parts = paths[file.index].split("/");
    for (let i = 0; i < parts.length; i++) {
      let child = node.children.get(parts[i]);
      if (!child) {
        child = { name: parts[i], children: new Map(), file: i === parts.length - 1 ? file : null };
        node.children.set(parts[i], child);
      }
      node = child;
    }
  }

  const tree = hierarchy(root, (node) => (node.children.size > 0 ? node.children.values() : null))
    .sum((node) => (node.file ? Math.pow(node.file.filled, 0.72) : 0))
    .sort((a, b) => (b.value ?? 0) - (a.value ?? 0));
  const plan = treemap<TreeNode>()
    .size([2.6, 1.7])
    .paddingInner(0.022)
    .paddingOuter(0.028)
    .tile(treemapSquarify.ratio(1.2))(tree);

  let longest = 1;
  for (const file of files) longest = Math.max(longest, file.rows);

  const plots: Plot[] = [];
  plan.each((node) => {
    const file = node.data.file;
    const plot = {
      name: node.data.name,
      depth: node.depth,
      isFile: file !== null,
      x0: node.x0 - 1.3,
      x1: node.x1 - 1.3,
      z0: 0.85 - node.y1,
      z1: 0.85 - node.y0,
    };
    plots.push(plot);
    if (!file) return;
    file.x0 = plot.x0;
    file.x1 = plot.x1;
    file.z0 = plot.z0;
    file.z1 = plot.z1;
    file.height = 0.78 * Math.sqrt(file.rows / longest);
  });
  return plots;
}

/** Turns the answer of the backend into what the scenes draw. */
export function readFilmData(data: FilmData): FilmRepo {
  const files: CodeFile[] = [];
  const paths: string[] = [];
  for (const { p: path, n: rows } of data.files ?? []) {
    paths.push(path);
    files.push({
      index: files.length, name: path.split("/").pop() ?? path, rows, filled: 0, pieces: [],
      x0: 0, x1: 0, z0: 0, z1: 0, height: 0, up: 0, dim: false,
    });
  }

  const pieces: Piece[] = [];
  /** For each file and row the piece that holds it. The last one wins: a method, not its class. */
  const owners: (Piece | undefined)[][] = [];
  for (let i = 0; i < files.length; i++) owners.push([]);
  for (const {
    f: fileIndex, s: firstRow, e: lastRow, n: name, k: kind, v: direction, o: place, g: group,
  } of data.pieces ?? []) {
    const piece: Piece = {
      index: pieces.length, file: files[fileIndex], firstRow, name, isClass: kind === "c", group: group ?? 0,
      direction: direction ?? null, place: place ?? null, lines: [], indent: Infinity,
      cardX: 0, cardY: 0, leaves: 0, arrived: 0, start: [0, 0, 1], reach: 1, px: 0, py: 0, depth: 0, color: 0,
    };
    pieces.push(piece);
    files[fileIndex].pieces.push(piece);
    for (let row = firstRow; row <= lastRow; row++) owners[fileIndex][row] = piece;
  }

  const lines: Line[] = [];
  for (const file of files) {
    const rows = data.files?.[file.index].L ?? [];
    for (let row = 0; row < rows.length; row++) {
      const [indent, length] = rows[row];
      if (!length) continue;
      const piece = owners[file.index][row + 1] ?? null;
      const line = {
        index: lines.length, file, row, indent, length, piece,
        indexInFile: file.filled++, indexInPiece: piece ? piece.lines.length : 0,
      };
      lines.push(line);
      if (piece) {
        piece.lines.push(line);
        piece.indent = Math.min(piece.indent, indent);
      }
    }
  }

  const near: FilmRepo["near"] = [];
  for (const example of data.near ?? []) {
    if (example[1].length > 0) near.push(example);
  }

  return {
    files, pieces, lines, near,
    plots: planGround(files, paths),
    calls: data.edges ?? [],
    net: data.net ?? [],
    chain: data.chain ?? [],
    hasDirections: filmParts(data).directions,
  };
}
