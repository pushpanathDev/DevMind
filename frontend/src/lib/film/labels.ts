import type { Piece } from "./data";
import { COLORS, GROUP_COLORS, clamp, ease, mix } from "./draw";
import type { Film } from "./scene";

export interface Label {
  text: string;
  x: number;
  y: number;
}

/** Names on the ground. One that would cover an earlier one is left out. */
export function drawLabels(film: Film, labels: Label[], alpha: number) {
  if (alpha <= 0) return;
  const { ctx } = film;
  const width = film.camera.width;
  ctx.font = `600 ${width < 560 ? 12 : 14}px ${film.font}`;
  ctx.textAlign = "center";
  ctx.lineWidth = 4;
  ctx.lineJoin = "round";
  const taken: { x: number; y: number; half: number }[] = [];
  for (const { text, x: wanted, y } of labels) {
    const half = ctx.measureText(text).width / 2 + 7;
    const x = Math.max(half, Math.min(width - half, wanted));
    if (taken.some((other) => Math.abs(other.x - x) < other.half + half && Math.abs(other.y - y) < 19)) continue;
    taken.push({ x, y, half });
    ctx.globalAlpha = alpha;
    ctx.strokeStyle = "rgba(10,11,14,.85)";
    ctx.strokeText(text, x, y);
    ctx.fillStyle = "#eceef2";
    ctx.fillText(text, x, y);
  }
  ctx.globalAlpha = 1;
}

/** Where the names of one example stood in the last frame, so that they glide. */
export interface NameMemory {
  first: Piece | null;
  y: Map<Piece, number>;
}

/** Pushes names apart until none is too close to the next one. ys are their heights from top to bottom. */
function spreadNames(ys: number[], gap: number) {
  for (let round = 0; round < 40; round++) {
    for (let i = 1; i < ys.length; i++) {
      const short = gap - (ys[i] - ys[i - 1]);
      if (short <= 0) continue;
      ys[i - 1] -= short / 2;
      ys[i] += short / 2;
    }
  }
}

/** One name at this height, right (1) or left (-1) of the globe, with a line to its point. way is how far it is drawn. */
function drawName(film: Film, piece: Piece, isMain: boolean, side: number, y: number, way: number) {
  const { ctx, camera } = film;
  const { width, midX, midY } = camera;
  const radius = camera.scale * 1.02;
  const small = width < 700;

  let size = small ? 13 : 16;
  if (isMain) size = small ? 15 : 20;
  ctx.font = `${isMain ? 700 : 500} ${size}px ${film.font}`;
  const textWidth = ctx.measureText(piece.name).width;
  // Outside the edge of the globe at this height, but inside the canvas.
  const edge = Math.sqrt(Math.max(0, radius * radius - (y - midY) ** 2));
  const away = Math.max(edge, Math.abs(piece.px - midX)) + (small ? 10 : 26);
  let x = Math.min(midX + away, width - 14 - textWidth);
  if (side < 0) x = Math.max(midX - away, 14 + textWidth);

  // The line from the point to its name.
  const dx = x - side * 8 - piece.px;
  const dy = y - piece.py;
  const long = Math.hypot(dx, dy) || 1;
  if (long > 14) {
    const end = 9 + (long - 9) * way;
    ctx.globalAlpha = 0.55 * way;
    ctx.strokeStyle = "#dfe5ee";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(piece.px + (dx / long) * 9, piece.py + (dy / long) * 9);
    ctx.lineTo(piece.px + (dx / long) * end, piece.py + (dy / long) * end);
    ctx.stroke();
  }

  ctx.globalAlpha = way;
  ctx.fillStyle = isMain ? "#fff" : COLORS[GROUP_COLORS[piece.group]];
  ctx.beginPath();
  ctx.arc(piece.px, piece.py, isMain ? 5 : 4, 0, 2 * Math.PI);
  ctx.fill();
  if (isMain) {
    ctx.globalAlpha = 0.5 * way;
    ctx.strokeStyle = "#fff";
    ctx.beginPath();
    ctx.arc(piece.px, piece.py, 10, 0, 2 * Math.PI);
    ctx.stroke();
    ctx.globalAlpha = way;
  }

  ctx.textAlign = side > 0 ? "left" : "right";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  ctx.lineWidth = 5;
  ctx.strokeStyle = "rgba(10,11,14,.8)";
  ctx.strokeText(piece.name, x, y);
  ctx.fillStyle = isMain ? "#fff" : "#c9d0da";
  ctx.fillText(piece.name, x, y);
  ctx.textBaseline = "alphabetic";
}

/** Names just outside the globe, level with their points. The first one is the function being explained. */
export function drawGlobeNames(film: Film, memory: NameMemory, first: Piece, others: Piece[], alpha: number) {
  if (memory.first !== first) {
    memory.first = first;
    memory.y = new Map();
  }
  if (alpha <= 0) return;
  const { ctx, camera } = film;
  const { width, height, midX } = camera;
  const radius = camera.scale * 1.02;
  const gap = width < 700 ? 23 : 29;

  for (const side of [1, -1]) {
    const list: Piece[] = [];
    for (const piece of [first, ...others]) {
      if ((piece.px < midX - radius * 0.12 ? -1 : 1) === side) list.push(piece);
    }
    if (list.length === 0) continue;
    list.sort((a, b) => a.py - b.py);

    const ys = list.map((piece) => piece.py);
    spreadNames(ys, gap);
    // All names of this side move together, so that they stay inside the canvas.
    const shift = Math.max(0, 26 - ys[0]) - Math.max(0, ys[ys.length - 1] - (height - 118));

    for (let i = 0; i < list.length; i++) {
      const piece = list[i];
      const before = memory.y.get(piece);
      const target = ys[i] + shift;
      const y = before === undefined || film.still ? target : mix(before, target, Math.min(1, film.globe.dt * 7));
      memory.y.set(piece, y);
      drawName(film, piece, piece === first, side, y, ease(clamp(alpha * 1.5 - i * 0.08)));
    }
  }
  ctx.globalAlpha = 1;
}
