import type { Piece } from "./data";
import { COLORS, GROUPS, clamp, ease, mix } from "./draw";
import type { Film } from "./scene";

export interface Label {
  text: string;
  x: number;
  y: number;
}

/** Names on the ground. One that would cover an earlier one is left out. */
export function drawLabels(film: Film, labels: Label[], alpha: number) {
  if (alpha <= 0) return;
  const { g } = film;
  const width = film.camera.width;
  g.font = `600 ${width < 560 ? 12 : 14}px ${film.font}`;
  g.textAlign = "center";
  g.lineWidth = 4;
  g.lineJoin = "round";
  const taken: { x: number; y: number; half: number }[] = [];
  for (const { text, x: wanted, y } of labels) {
    const half = g.measureText(text).width / 2 + 7;
    const x = Math.max(half, Math.min(width - half, wanted));
    if (taken.some((other) => Math.abs(other.x - x) < other.half + half && Math.abs(other.y - y) < 19)) continue;
    taken.push({ x, y, half });
    g.globalAlpha = alpha;
    g.strokeStyle = "rgba(10,11,14,.85)";
    g.strokeText(text, x, y);
    g.fillStyle = "#eceef2";
    g.fillText(text, x, y);
  }
  g.globalAlpha = 1;
}

/** Where the names of one example stood in the last picture, so that they glide. */
export interface NameMemory {
  first: Piece | null;
  y: Map<Piece, number>;
}

/** Names just outside the globe, level with their points. The first one is the function being explained. */
export function drawGlobeNames(film: Film, memory: NameMemory, first: Piece, others: Piece[], alpha: number) {
  if (memory.first !== first) {
    memory.first = first;
    memory.y = new Map();
  }
  if (alpha <= 0) return;
  const { g, camera } = film;
  const { width, height, midX, midY } = camera;
  const radius = camera.scale * 1.02;
  const small = width < 700;
  const gap = small ? 23 : 29;

  for (const side of [1, -1]) {
    const list: Piece[] = [];
    for (const piece of [first, ...others]) {
      if ((piece.px < midX - radius * 0.12 ? -1 : 1) === side) list.push(piece);
    }
    if (list.length === 0) continue;
    list.sort((a, b) => a.py - b.py);

    // Push names apart until none is too close to the next one, then keep them inside the picture.
    const ys = list.map((piece) => piece.py);
    const last = ys.length - 1;
    for (let round = 0; round < 40; round++) {
      for (let i = 1; i <= last; i++) {
        const short = gap - (ys[i] - ys[i - 1]);
        if (short <= 0) continue;
        ys[i - 1] -= short / 2;
        ys[i] += short / 2;
      }
    }
    const shift = Math.max(0, 26 - ys[0]) - Math.max(0, ys[last] - (height - 118));

    for (let i = 0; i < list.length; i++) {
      const piece = list[i];
      const main = piece === first;
      const before = memory.y.get(piece);
      const target = ys[i] + shift;
      const y = before === undefined || film.still ? target : mix(before, target, Math.min(1, film.globe.dt * 7));
      memory.y.set(piece, y);

      let size = main ? 20 : 16;
      if (small) size = main ? 15 : 13;
      g.font = `${main ? 700 : 500} ${size}px ${film.font}`;
      const textWidth = g.measureText(piece.name).width;
      const edge = Math.sqrt(Math.max(0, radius * radius - (y - midY) ** 2));
      let x = midX + side * (Math.max(edge, Math.abs(piece.px - midX)) + (small ? 10 : 26));
      x = side > 0 ? Math.min(x, width - 14 - textWidth) : Math.max(x, 14 + textWidth);

      // The line from the point to its name.
      const v = ease(clamp(alpha * 1.5 - i * 0.08));
      const dx = x - side * 8 - piece.px;
      const dy = y - piece.py;
      const long = Math.hypot(dx, dy) || 1;
      if (long > 14) {
        const end = 9 + (long - 9) * v;
        g.globalAlpha = 0.55 * v;
        g.strokeStyle = "#dfe5ee";
        g.lineWidth = 1;
        g.beginPath();
        g.moveTo(piece.px + (dx / long) * 9, piece.py + (dy / long) * 9);
        g.lineTo(piece.px + (dx / long) * end, piece.py + (dy / long) * end);
        g.stroke();
      }

      g.globalAlpha = v;
      g.fillStyle = main ? "#fff" : COLORS[GROUPS[piece.group]];
      g.beginPath();
      g.arc(piece.px, piece.py, main ? 5 : 4, 0, 7);
      g.fill();
      if (main) {
        g.globalAlpha = 0.5 * v;
        g.strokeStyle = "#fff";
        g.beginPath();
        g.arc(piece.px, piece.py, 10, 0, 7);
        g.stroke();
        g.globalAlpha = v;
      }

      g.textAlign = side > 0 ? "left" : "right";
      g.textBaseline = "middle";
      g.lineJoin = "round";
      g.lineWidth = 5;
      g.strokeStyle = "rgba(10,11,14,.8)";
      g.strokeText(piece.name, x, y);
      g.fillStyle = main ? "#fff" : "#c9d0da";
      g.fillText(piece.name, x, y);
      g.textBaseline = "alphabetic";
    }
  }
  g.globalAlpha = 1;
}
