import type { CodeKind } from "../codeColors";
import { clamp, ease, mix } from "../film/draw";
import { fileName } from "../sources";
import type { Camera } from "./camera";
import type { Building } from "./city";
import type { CodeRow, Piece } from "./pictures";

/** The fonts of the page for text on a canvas. */
export interface Fonts {
  sans: string;
  mono: string;
}

/** A shape with upright sides: x, top and bottom on the left, then on the right. */
export type Quad = [number, number, number, number, number, number];

/** More cards than this have no room in the stack. */
export const MAX_CARDS = 4;

const WIDTH = 440;
const HEIGHT = 220;
const HEADER = 38;
const ROW = 18.5;
/** The sheets are drawn bigger than they are shown, so that they stay sharp. */
const SHARP = 2;

/** A card on the screen. */
export interface Card {
  piece: Piece;
  building: Building | null;
  /** Its place in the stack, 0 is in front, and the size of the stack. */
  slot: number;
  count: number;
  leaving: boolean;
  /** Where it was when the picture started. Null when it comes out of its building. */
  from: Quad | null;
  alphaFrom: number;
  detailFrom: number;
  /** When it sets off and how long it takes, in seconds of the picture. */
  start: number;
  seconds: number;
  /** Where it is now, how visible it is, and if it shows bars (0) or real code (1). */
  quad: Quad;
  alpha: number;
  detail: number;
  /** Drawn once, when they are needed. */
  bars: HTMLCanvasElement | null;
  sheet: HTMLCanvasElement | null;
}

export const CODE_COLORS: Record<CodeKind, string> = {
  plain: "#c4ccd8",
  keyword: "#d5b3ee",
  string: "#e6c08a",
  comment: "#7d8694",
};

/** Draws one line of code in its colours. The plain parts of a lit line are white. */
export function drawCode(g: CanvasRenderingContext2D, row: CodeRow, x: number, y: number, lit: boolean) {
  for (const { kind, text } of row.parts) {
    g.fillStyle = lit && kind === "plain" ? "#fff" : CODE_COLORS[kind];
    g.fillText(text, x, y);
    x += g.measureText(text).width;
  }
}

/** Sets the font for code. A little space between the letters keeps != from becoming one sign. */
export function setCodeFont(g: CanvasRenderingContext2D, fonts: Fonts, size: number) {
  g.font = `${size}px ${fonts.mono}`;
  g.letterSpacing = "0.01px";
}

/** The text, cut at the end if it is too long. */
function cutText(g: CanvasRenderingContext2D, text: string, width: number): string {
  if (g.measureText(text).width <= width) return text;
  let end = text.length;
  while (end > 1 && g.measureText(`${text.slice(0, end)}…`).width > width) end--;
  return `${text.slice(0, end)}…`;
}

function drawHeader(g: CanvasRenderingContext2D, piece: Piece, fonts: Fonts) {
  g.font = `700 15.5px ${fonts.sans}`;
  g.fillStyle = "#fff";
  const name = cutText(g, piece.name, WIDTH - 36);
  g.fillText(name, 18, 20);
  const nameEnd = 18 + g.measureText(name).width;

  const file = fileName(piece.file);
  if (!file || file === piece.name) return;
  const place = `${file}:${piece.call ?? piece.start}`;
  g.font = `500 13.5px ${fonts.sans}`;
  g.fillStyle = "#8f9bab";
  if (nameEnd + 20 + g.measureText(place).width > WIDTH - 18) return;
  g.textAlign = "right";
  g.fillText(place, WIDTH - 18, 20);
  g.textAlign = "left";
}

/** Draws the code of a piece on a sheet, or only bars for it while the card is on its way. */
function drawSheet(piece: Piece, fonts: Fonts, asBars: boolean): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH * SHARP;
  canvas.height = HEIGHT * SHARP;
  const g = canvas.getContext("2d")!;
  g.scale(SHARP, SHARP);
  const paper = g.createLinearGradient(0, 0, 0, HEIGHT);
  paper.addColorStop(0, "#1a2331");
  paper.addColorStop(1, "#10161f");
  g.beginPath();
  g.roundRect(0.5, 0.5, WIDTH - 1, HEIGHT - 1, 12);
  g.fillStyle = paper;
  g.fill();
  g.save();
  g.clip();

  g.textBaseline = "middle";
  if (!asBars) drawHeader(g, piece, fonts);
  // A caller starts with the line that calls, because only its top is seen in the stack.
  let first = 0;
  for (let i = 0; i < piece.rows.length; i++) {
    if (piece.call !== null && piece.rows[i].number === piece.call) first = i;
  }
  for (let i = first; i < piece.rows.length; i++) {
    const row = piece.rows[i];
    const top = HEADER + (i - first) * ROW;
    const y = top + ROW / 2;
    if (y > HEIGHT) break;
    const calls = piece.call !== null && row.number === piece.call;
    if (calls) {
      g.fillStyle = "rgba(140,200,255,.13)";
      g.fillRect(0, top, WIDTH, ROW);
      g.fillStyle = "#8cc8ff";
      g.fillRect(0, top, 3, ROW);
    }
    setCodeFont(g, fonts, 12.2);
    if (asBars) {
      const text = row.text.trim();
      const letter = g.measureText("0").width;
      g.fillStyle = "#8cc8ff";
      g.globalAlpha = 0.85;
      g.fillRect(52 + (row.text.length - row.text.trimStart().length) * letter, y - 2, text.length * letter, 4);
      g.globalAlpha = 1;
      continue;
    }
    g.fillStyle = "#57616f";
    g.textAlign = "right";
    if (row.number !== null) g.fillText(String(row.number), 40, y);
    g.textAlign = "left";
    drawCode(g, row, 52, y, calls);
  }

  // Long lines fade out at the right side.
  const side = g.createLinearGradient(WIDTH - 70, 0, WIDTH, 0);
  side.addColorStop(0, "rgba(18,25,36,0)");
  side.addColorStop(1, "rgba(18,25,36,1)");
  g.fillStyle = side;
  g.fillRect(WIDTH - 70, HEADER, 70, HEIGHT);
  g.restore();
  g.strokeStyle = "rgba(160,205,255,.34)";
  g.beginPath();
  g.roundRect(0.5, 0.5, WIDTH - 1, HEIGHT - 1, 12);
  g.stroke();
  return canvas;
}

/** Draws a picture into a shape with upright sides, in strips, so that it can turn in space. */
export function drawInto(g: CanvasRenderingContext2D, image: HTMLCanvasElement, quad: Quad, alpha: number) {
  const [x0, top0, bottom0, x1, top1, bottom1] = quad;
  if (alpha <= 0 || x1 <= x0) return;
  const flat = Math.abs(top0 - top1) < 0.6 && Math.abs(bottom0 - bottom1) < 0.6;
  const strips = flat ? 1 : 36;
  const width = (x1 - x0) / strips;
  g.globalAlpha = alpha;
  for (let i = 0; i < strips; i++) {
    const k = (i + 0.5) / strips;
    const top = mix(top0, top1, k);
    g.drawImage(
      image, (image.width * i) / strips, 0, image.width / strips, image.height,
      x0 + width * i, top, width + (flat ? 0 : 0.7), mix(bottom0, bottom1, k) - top,
    );
  }
  g.globalAlpha = 1;
}

export function blendQuad(a: Quad, b: Quad, k: number): Quad {
  return [
    mix(a[0], b[0], k), mix(a[1], b[1], k), mix(a[2], b[2], k), mix(a[3], b[3], k), mix(a[4], b[4], k), mix(a[5], b[5], k),
  ];
}

export function moveQuad([x0, top0, bottom0, x1, top1, bottom1]: Quad, up: number): Quad {
  return [x0, top0 - up, bottom0 - up, x1, top1 - up, bottom1 - up];
}

/** Where a piece sits in the front wall of its building. Without a building: a thin line in the middle of the ground. */
export function wallQuad(camera: Camera, piece: Piece, building: Building | null): Quad {
  if (!building) {
    camera.project(0, 0, 0);
    const { x, y } = camera;
    return [x - 60, y - 2, y + 2, x + 60, y - 2, y + 2];
  }
  const { x0, x1, z0, rows } = building;
  const height = building.height * building.up;
  const top = height * (1 - clamp((piece.start - 1) / rows));
  const bottom = height * (1 - clamp(piece.end / rows));
  camera.project(x0, top, z0);
  const left = camera.x;
  const top0 = camera.y;
  camera.project(x0, bottom, z0);
  const bottom0 = camera.y;
  camera.project(x1, top, z0);
  const right = camera.x;
  const top1 = camera.y;
  camera.project(x1, bottom, z0);
  return [left, top0, bottom0, right, top1, camera.y];
}

/** A place in the stack. The cards behind the first one stand higher and are smaller. */
export function slotQuad(camera: Camera, slot: number, count: number): Quad {
  const { width, height, small } = camera;
  const scale = Math.pow(small ? 0.9 : 0.915, slot);
  const w = Math.min(small ? width * 0.8 : width * 0.6, WIDTH) * scale;
  const h = w * (HEIGHT / WIDTH);
  const right = width - (small ? 14 : 26) - slot * (small ? 4 : 10);
  let top = height * 0.5 - h * 0.46;
  if (count > 1) top = height - (small ? 150 : 160) - slot * (small ? 40 : 53);
  return [right - w, top, top + h, right, top, top + h];
}

/** The blue light under a card. */
export function drawGlow(g: CanvasRenderingContext2D, quad: Quad, alpha: number) {
  if (alpha <= 0) return;
  const x = (quad[0] + quad[3]) / 2;
  const y = quad[2];
  const w = quad[3] - quad[0];
  const glow = g.createRadialGradient(x, y, 0, x, y, Math.max(1, w * 0.62));
  glow.addColorStop(0, "rgba(84,140,255,.34)");
  glow.addColorStop(1, "rgba(84,140,255,0)");
  g.save();
  g.globalAlpha = alpha;
  g.translate(0, y);
  g.scale(1, 0.34);
  g.translate(0, -y);
  g.fillStyle = glow;
  g.fillRect(x - w, y - w, 2 * w, 2 * w);
  g.restore();
}

/** Moves a card to where it is after this many seconds of the picture. */
export function moveCard(camera: Camera, card: Card, seconds: number) {
  if (card.leaving && card.from) {
    card.quad = moveQuad(card.from, ease(seconds / 0.6) * (60 + card.slot * 30));
    card.alpha = card.alphaFrom * (1 - clamp(seconds / 0.35));
    return;
  }
  const way = ease((seconds - card.start) / card.seconds);
  const goal = slotQuad(camera, card.slot, card.count);
  if (card.from) {
    card.quad = blendQuad(card.from, goal, way);
    card.alpha = mix(card.alphaFrom, 1, clamp(seconds / 0.2));
    card.detail = mix(card.detailFrom, 1, clamp(seconds / 0.3));
    return;
  }
  const lift = Math.sin(way * Math.PI) * camera.height * 0.07;
  card.quad = moveQuad(blendQuad(wallQuad(camera, card.piece, card.building), goal, way), lift);
  card.alpha = clamp((seconds - card.start) / 0.15);
  card.detail = clamp((way - 0.5) / 0.4);
}

export function drawCard(g: CanvasRenderingContext2D, card: Card, fonts: Fonts) {
  if (card.alpha <= 0) return;
  drawGlow(g, card.quad, 0.9 * card.alpha * card.detail);
  if (card.detail < 1) {
    card.bars ??= drawSheet(card.piece, fonts, true);
    drawInto(g, card.bars, card.quad, card.alpha * (1 - clamp((card.detail - 0.15) / 0.85)));
  }
  if (card.detail > 0) {
    card.sheet ??= drawSheet(card.piece, fonts, false);
    drawInto(g, card.sheet, card.quad, card.alpha * card.detail);
  }
}
