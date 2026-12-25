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

/** A shape with upright sides: where each side is, and its top and bottom. */
export interface Quad {
  left: number;
  leftTop: number;
  leftBottom: number;
  right: number;
  rightTop: number;
  rightBottom: number;
}

/** The shape of a card before its first frame. */
export const NO_QUAD: Quad = { left: 0, leftTop: 0, leftBottom: 0, right: 0, rightTop: 0, rightBottom: 0 };

/** More cards than this have no room in the stack. */
export const MAX_CARDS = 4;

const WIDTH = 440;
const HEIGHT = 220;
const HEADER = 38;
const ROW_HEIGHT = 18.5;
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

const CODE_COLORS: Record<CodeKind, string> = {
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

/** Draws one line of a sheet: its number and its code, or a bar for it. A line that calls is lit. */
function drawRow(g: CanvasRenderingContext2D, row: CodeRow, fonts: Fonts, top: number, calls: boolean, asBars: boolean) {
  const y = top + ROW_HEIGHT / 2;
  if (calls) {
    g.fillStyle = "rgba(140,200,255,.13)";
    g.fillRect(0, top, WIDTH, ROW_HEIGHT);
    g.fillStyle = "#8cc8ff";
    g.fillRect(0, top, 3, ROW_HEIGHT);
  }
  setCodeFont(g, fonts, 12.2);
  if (asBars) {
    const text = row.text.trim();
    const letter = g.measureText("0").width;
    g.fillStyle = "#8cc8ff";
    g.globalAlpha = 0.85;
    g.fillRect(52 + (row.text.length - row.text.trimStart().length) * letter, y - 2, text.length * letter, 4);
    g.globalAlpha = 1;
    return;
  }
  g.fillStyle = "#57616f";
  g.textAlign = "right";
  if (row.number !== null) g.fillText(String(row.number), 40, y);
  g.textAlign = "left";
  drawCode(g, row, 52, y, calls);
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
    const top = HEADER + (i - first) * ROW_HEIGHT;
    if (top + ROW_HEIGHT / 2 > HEIGHT) break;
    const calls = piece.call !== null && row.number === piece.call;
    drawRow(g, row, fonts, top, calls, asBars);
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
  const { left, leftTop, leftBottom, right, rightTop, rightBottom } = quad;
  if (alpha <= 0 || right <= left) return;
  const flat = Math.abs(leftTop - rightTop) < 0.6 && Math.abs(leftBottom - rightBottom) < 0.6;
  const strips = flat ? 1 : 36;
  const width = (right - left) / strips;
  g.globalAlpha = alpha;
  for (let i = 0; i < strips; i++) {
    // The middle of this strip, as a share of the width.
    const across = (i + 0.5) / strips;
    const top = mix(leftTop, rightTop, across);
    g.drawImage(
      image, (image.width * i) / strips, 0, image.width / strips, image.height,
      left + width * i, top, width + (flat ? 0 : 0.7), mix(leftBottom, rightBottom, across) - top,
    );
  }
  g.globalAlpha = 1;
}

/** A shape on the way from a to b. */
export function blendQuad(a: Quad, b: Quad, way: number): Quad {
  return {
    left: mix(a.left, b.left, way),
    leftTop: mix(a.leftTop, b.leftTop, way),
    leftBottom: mix(a.leftBottom, b.leftBottom, way),
    right: mix(a.right, b.right, way),
    rightTop: mix(a.rightTop, b.rightTop, way),
    rightBottom: mix(a.rightBottom, b.rightBottom, way),
  };
}

function moveQuad(quad: Quad, up: number): Quad {
  return {
    left: quad.left,
    leftTop: quad.leftTop - up,
    leftBottom: quad.leftBottom - up,
    right: quad.right,
    rightTop: quad.rightTop - up,
    rightBottom: quad.rightBottom - up,
  };
}

/** Where a piece sits in the front wall of its building. Without a building: a thin line in the middle of the ground. */
export function wallQuad(camera: Camera, piece: Piece, building: Building | null): Quad {
  if (!building) {
    camera.project(0, 0, 0);
    const { x, y } = camera;
    return { left: x - 60, leftTop: y - 2, leftBottom: y + 2, right: x + 60, rightTop: y - 2, rightBottom: y + 2 };
  }
  const { x0, x1, z0, rows } = building;
  const height = building.height * building.up;
  const top = height * (1 - clamp((piece.start - 1) / rows));
  const bottom = height * (1 - clamp(piece.end / rows));
  camera.project(x0, top, z0);
  const left = camera.x;
  const leftTop = camera.y;
  camera.project(x0, bottom, z0);
  const leftBottom = camera.y;
  camera.project(x1, top, z0);
  const right = camera.x;
  const rightTop = camera.y;
  camera.project(x1, bottom, z0);
  return { left, leftTop, leftBottom, right, rightTop, rightBottom: camera.y };
}

/** A place in the stack. The cards behind the first one stand higher and are smaller. */
function slotQuad(camera: Camera, slot: number, count: number): Quad {
  const { width, height, small } = camera;
  const scale = Math.pow(small ? 0.9 : 0.915, slot);
  const w = Math.min(small ? width * 0.8 : width * 0.6, WIDTH) * scale;
  const h = w * (HEIGHT / WIDTH);
  const right = width - (small ? 14 : 26) - slot * (small ? 4 : 10);
  let top = height * 0.5 - h * 0.46;
  if (count > 1) top = height - (small ? 150 : 160) - slot * (small ? 40 : 53);
  return { left: right - w, leftTop: top, leftBottom: top + h, right, rightTop: top, rightBottom: top + h };
}

/** The blue light under a card. */
export function drawGlow(g: CanvasRenderingContext2D, quad: Quad, alpha: number) {
  if (alpha <= 0) return;
  const x = (quad.left + quad.right) / 2;
  const y = quad.leftBottom;
  const w = quad.right - quad.left;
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

/** A light that runs through the stack once: from the callers to the function, or from it to what it calls. */
export function drawPulse(g: CanvasRenderingContext2D, camera: Camera, cards: Card[], callers: boolean, seconds: number) {
  const way = (seconds - 1.75) / 0.7;
  if (way <= 0 || way >= 1.35) return;
  g.globalCompositeOperation = "lighter";
  g.strokeStyle = "#bfe0ff";
  g.lineWidth = 2.5;
  g.shadowColor = "#8cc8ff";
  g.shadowBlur = 22;
  for (const { slot, count, leaving } of cards) {
    if (leaving || count < 2) continue;
    const turn = callers ? count - 1 - slot : slot;
    const bright = clamp(1 - Math.abs(way * 3.2 - turn) / 0.9);
    if (bright <= 0) continue;
    const { left, leftTop, leftBottom, right } = slotQuad(camera, slot, count);
    g.globalAlpha = bright * 0.9;
    g.beginPath();
    // Of a card behind another one only the top is seen.
    const below = slot > 0 ? slotQuad(camera, slot - 1, count).leftTop : leftBottom;
    g.roundRect(left, leftTop, right - left, below - leftTop, 12);
    g.stroke();
  }
  g.shadowBlur = 0;
  g.globalCompositeOperation = "source-over";
}
