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
export function drawCode(ctx: CanvasRenderingContext2D, row: CodeRow, x: number, y: number, lit: boolean) {
  for (const { kind, text } of row.parts) {
    ctx.fillStyle = lit && kind === "plain" ? "#fff" : CODE_COLORS[kind];
    ctx.fillText(text, x, y);
    x += ctx.measureText(text).width;
  }
}

/** Sets the font for code. A little space between the letters keeps != from becoming one sign. */
export function setCodeFont(ctx: CanvasRenderingContext2D, fonts: Fonts, size: number) {
  ctx.font = `${size}px ${fonts.mono}`;
  ctx.letterSpacing = "0.01px";
}

/** The text, cut at the end if it is too long. */
function cutText(ctx: CanvasRenderingContext2D, text: string, width: number): string {
  if (ctx.measureText(text).width <= width) return text;
  let end = text.length;
  while (end > 1 && ctx.measureText(`${text.slice(0, end)}…`).width > width) end--;
  return `${text.slice(0, end)}…`;
}

function drawHeader(ctx: CanvasRenderingContext2D, piece: Piece, fonts: Fonts) {
  ctx.font = `700 15.5px ${fonts.sans}`;
  ctx.fillStyle = "#fff";
  const name = cutText(ctx, piece.name, WIDTH - 36);
  ctx.fillText(name, 18, 20);
  const nameEnd = 18 + ctx.measureText(name).width;

  const file = fileName(piece.file);
  if (!file || file === piece.name) return;
  const place = `${file}:${piece.call ?? piece.start}`;
  ctx.font = `500 13.5px ${fonts.sans}`;
  ctx.fillStyle = "#8f9bab";
  if (nameEnd + 20 + ctx.measureText(place).width > WIDTH - 18) return;
  ctx.textAlign = "right";
  ctx.fillText(place, WIDTH - 18, 20);
  ctx.textAlign = "left";
}

/** Draws one line of a sheet: its number and its code, or a bar for it. A line that calls is lit. */
function drawRow(ctx: CanvasRenderingContext2D, row: CodeRow, fonts: Fonts, top: number, calls: boolean, asBars: boolean) {
  const y = top + ROW_HEIGHT / 2;
  if (calls) {
    ctx.fillStyle = "rgba(140,200,255,.13)";
    ctx.fillRect(0, top, WIDTH, ROW_HEIGHT);
    ctx.fillStyle = "#8cc8ff";
    ctx.fillRect(0, top, 3, ROW_HEIGHT);
  }
  setCodeFont(ctx, fonts, 12.2);
  if (asBars) {
    const text = row.text.trim();
    const letter = ctx.measureText("0").width;
    ctx.fillStyle = "#8cc8ff";
    ctx.globalAlpha = 0.85;
    ctx.fillRect(52 + (row.text.length - row.text.trimStart().length) * letter, y - 2, text.length * letter, 4);
    ctx.globalAlpha = 1;
    return;
  }
  ctx.fillStyle = "#57616f";
  ctx.textAlign = "right";
  if (row.number !== null) ctx.fillText(String(row.number), 40, y);
  ctx.textAlign = "left";
  drawCode(ctx, row, 52, y, calls);
}

/** Draws the code of a piece on a sheet, or only bars for it while the card is on its way. */
function drawSheet(piece: Piece, fonts: Fonts, asBars: boolean): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH * SHARP;
  canvas.height = HEIGHT * SHARP;
  const ctx = canvas.getContext("2d")!;
  ctx.scale(SHARP, SHARP);
  const paper = ctx.createLinearGradient(0, 0, 0, HEIGHT);
  paper.addColorStop(0, "#1a2331");
  paper.addColorStop(1, "#10161f");
  ctx.beginPath();
  ctx.roundRect(0.5, 0.5, WIDTH - 1, HEIGHT - 1, 12);
  ctx.fillStyle = paper;
  ctx.fill();
  ctx.save();
  ctx.clip();

  ctx.textBaseline = "middle";
  if (!asBars) drawHeader(ctx, piece, fonts);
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
    drawRow(ctx, row, fonts, top, calls, asBars);
  }

  // Long lines fade out at the right side.
  const side = ctx.createLinearGradient(WIDTH - 70, 0, WIDTH, 0);
  side.addColorStop(0, "rgba(18,25,36,0)");
  side.addColorStop(1, "rgba(18,25,36,1)");
  ctx.fillStyle = side;
  ctx.fillRect(WIDTH - 70, HEADER, 70, HEIGHT);
  ctx.restore();
  ctx.strokeStyle = "rgba(160,205,255,.34)";
  ctx.beginPath();
  ctx.roundRect(0.5, 0.5, WIDTH - 1, HEIGHT - 1, 12);
  ctx.stroke();
  return canvas;
}

/** Draws a picture into a shape with upright sides, in strips, so that it can turn in space. */
export function drawInto(ctx: CanvasRenderingContext2D, image: HTMLCanvasElement, quad: Quad, alpha: number) {
  const { left, leftTop, leftBottom, right, rightTop, rightBottom } = quad;
  if (alpha <= 0 || right <= left) return;
  const flat = Math.abs(leftTop - rightTop) < 0.6 && Math.abs(leftBottom - rightBottom) < 0.6;
  const strips = flat ? 1 : 36;
  const width = (right - left) / strips;
  ctx.globalAlpha = alpha;
  for (let i = 0; i < strips; i++) {
    // The middle of this strip, as a share of the width.
    const across = (i + 0.5) / strips;
    const top = mix(leftTop, rightTop, across);
    ctx.drawImage(
      image, (image.width * i) / strips, 0, image.width / strips, image.height,
      left + width * i, top, width + (flat ? 0 : 0.7), mix(leftBottom, rightBottom, across) - top,
    );
  }
  ctx.globalAlpha = 1;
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
export function drawGlow(ctx: CanvasRenderingContext2D, quad: Quad, alpha: number) {
  if (alpha <= 0) return;
  const x = (quad.left + quad.right) / 2;
  const y = quad.leftBottom;
  const w = quad.right - quad.left;
  const glow = ctx.createRadialGradient(x, y, 0, x, y, Math.max(1, w * 0.62));
  glow.addColorStop(0, "rgba(84,140,255,.34)");
  glow.addColorStop(1, "rgba(84,140,255,0)");
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(0, y);
  ctx.scale(1, 0.34);
  ctx.translate(0, -y);
  ctx.fillStyle = glow;
  ctx.fillRect(x - w, y - w, 2 * w, 2 * w);
  ctx.restore();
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

export function drawCard(ctx: CanvasRenderingContext2D, card: Card, fonts: Fonts) {
  if (card.alpha <= 0) return;
  drawGlow(ctx, card.quad, 0.9 * card.alpha * card.detail);
  if (card.detail < 1) {
    card.bars ??= drawSheet(card.piece, fonts, true);
    drawInto(ctx, card.bars, card.quad, card.alpha * (1 - clamp((card.detail - 0.15) / 0.85)));
  }
  if (card.detail > 0) {
    card.sheet ??= drawSheet(card.piece, fonts, false);
    drawInto(ctx, card.sheet, card.quad, card.alpha * card.detail);
  }
}

/** A light that runs through the stack once: from the callers to the function, or from it to what it calls. */
export function drawPulse(ctx: CanvasRenderingContext2D, camera: Camera, cards: Card[], callers: boolean, seconds: number) {
  const way = (seconds - 1.75) / 0.7;
  if (way <= 0 || way >= 1.35) return;
  ctx.globalCompositeOperation = "lighter";
  ctx.strokeStyle = "#bfe0ff";
  ctx.lineWidth = 2.5;
  ctx.shadowColor = "#8cc8ff";
  ctx.shadowBlur = 22;
  for (const { slot, count, leaving } of cards) {
    if (leaving || count < 2) continue;
    const turn = callers ? count - 1 - slot : slot;
    const bright = clamp(1 - Math.abs(way * 3.2 - turn) / 0.9);
    if (bright <= 0) continue;
    const { left, leftTop, leftBottom, right } = slotQuad(camera, slot, count);
    ctx.globalAlpha = bright * 0.9;
    ctx.beginPath();
    // Of a card behind another one only the top is seen.
    const below = slot > 0 ? slotQuad(camera, slot - 1, count).leftTop : leftBottom;
    ctx.roundRect(left, leftTop, right - left, below - leftTop, 12);
    ctx.stroke();
  }
  ctx.shadowBlur = 0;
  ctx.globalCompositeOperation = "source-over";
}
