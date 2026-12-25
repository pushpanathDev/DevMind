import type { Camera, Point } from "./camera";
import type { Building } from "./city";

const DARK = "#0a0f17";
const BLUE = "#8cc8ff";
/** The part of a wall that lines of code fill, for lines of up to 84 characters. */
const PADDING = 0.06;
const COLUMNS = 84;

/** The matches of a search in one building. */
export interface Hit {
  building: Building;
  /** Numbers of the lines, counted from 1. */
  lines: number[];
  /** How bright the lines are, now and when the picture started. */
  alpha: number;
  alphaFrom: number;
  /** The size of the number on the roof, 0 to 1. It is a little bigger for a moment. */
  size: number;
}

function fillShape(ctx: CanvasRenderingContext2D, camera: Camera, color: string, points: Point[]) {
  ctx.fillStyle = color;
  ctx.beginPath();
  camera.trace(ctx, points);
  ctx.closePath();
  ctx.fill();
}

/** Where a line of code starts and ends on a wall, as a share of its width. */
function lineEnds([indent, length]: [number, number]): [number, number] {
  const start = PADDING + (indent / COLUMNS) * 0.88;
  return [start, Math.min(0.95, start + (length / COLUMNS) * 0.88)];
}

/** Adds rows of a file to the current path, on the front or the right wall. Returns the width of a stroke. */
function traceRows(
  ctx: CanvasRenderingContext2D, camera: Camera, b: Building, first: number, end: number, lift: number, front: boolean,
): number {
  camera.project(b.x0, 0, b.z0);
  const bottom = camera.y;
  camera.project(b.x0, b.height, b.z0);
  const pixels = (Math.abs(bottom - camera.y) * b.up) / b.rows;
  // Lines that would lie on each other are drawn as one.
  const step = Math.max(1, Math.round(1.55 / Math.max(0.05, pixels)));
  const top = b.height * b.up;

  for (let row = first; row < end; row += step) {
    // The first line with text stands for all lines of this step.
    let line = b.lines[row];
    for (let next = row + 1; next < Math.min(end, row + step); next++) {
      if (line?.[1]) break;
      line = b.lines[next];
    }
    if (!line?.[1]) continue;
    const y = top * (1 - (row + 0.5) / b.rows) + lift;
    const [start, stop] = lineEnds(line);
    const w = b.x1 - b.x0;
    const d = b.z1 - b.z0;
    if (front) camera.trace(ctx, [[b.x0 + w * start, y, b.z0], [b.x0 + w * stop, y, b.z0]]);
    else camera.trace(ctx, [[b.x1, y, b.z0 + d * start], [b.x1, y, b.z0 + d * stop]]);
  }
  return Math.max(0.8, Math.min(2.6, pixels * step * 0.55));
}

/** The rows from first to end as a block with a roof. lift raises it above the rest of the building. */
function drawBlock(
  ctx: CanvasRenderingContext2D, camera: Camera, b: Building, first: number, end: number, lift: number,
) {
  if (end - first < 2 && b.rows > 1) return;
  const { x0, x1, z0, z1, bright } = b;
  const height = b.height * b.up;
  const top = height * (1 - first / b.rows) + lift;
  const bottom = height * (1 - end / b.rows) + lift;
  ctx.globalAlpha = 1;
  fillShape(ctx, camera, DARK, [[x1, bottom, z0], [x1, bottom, z1], [x1, top, z1], [x1, top, z0]]);
  fillShape(ctx, camera, "#0e1520", [[x0, bottom, z0], [x1, bottom, z0], [x1, top, z0], [x0, top, z0]]);
  fillShape(ctx, camera, "#1a2536", [[x0, top, z0], [x1, top, z0], [x1, top, z1], [x0, top, z1]]);
  // The path of the roof is still there.
  ctx.strokeStyle = BLUE;
  ctx.lineWidth = 1;
  ctx.globalAlpha = 0.12 + 0.4 * bright;
  ctx.stroke();

  ctx.globalAlpha = 0.16 + 0.62 * bright;
  ctx.beginPath();
  ctx.lineWidth = traceRows(ctx, camera, b, first, end, lift, true);
  ctx.stroke();
  ctx.globalAlpha = 0.07 + 0.25 * bright;
  ctx.beginPath();
  traceRows(ctx, camera, b, first, end, lift, false);
  ctx.stroke();
}

/** A bright edge where a function has left the building. */
function drawCut(ctx: CanvasRenderingContext2D, camera: Camera, b: Building, y: number, alpha: number) {
  camera.project(b.x0, y, b.z0);
  const fromX = camera.x;
  const fromY = camera.y;
  camera.project(b.x1, y, b.z0);
  const midX = (fromX + camera.x) / 2;
  const midY = (fromY + camera.y) / 2;
  const glow = ctx.createRadialGradient(midX, midY, 0, midX, midY, 60);
  glow.addColorStop(0, "rgba(140,200,255,.2)");
  glow.addColorStop(1, "rgba(140,200,255,0)");
  ctx.globalAlpha = alpha;
  ctx.fillStyle = glow;
  ctx.fillRect(midX - 60, midY - 60, 120, 120);
  ctx.globalAlpha = 0.95 * alpha;
  ctx.strokeStyle = "#e6f3ff";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(fromX, fromY);
  ctx.lineTo(camera.x, camera.y);
  ctx.stroke();
}

export function drawBuilding(ctx: CanvasRenderingContext2D, camera: Camera, b: Building) {
  if (b.up < 0.01) return;
  const { gap } = b;
  if (!gap || gap.open <= 0) {
    drawBlock(ctx, camera, b, 0, b.rows, 0);
    return;
  }
  // The lower part first, then the part above the gap, which is lifted.
  const lift = gap.open * 0.16;
  drawBlock(ctx, camera, b, gap.end, b.rows, 0);
  drawBlock(ctx, camera, b, 0, gap.start, lift);
  const height = b.height * b.up;
  ctx.globalCompositeOperation = "lighter";
  drawCut(ctx, camera, b, height * (1 - gap.start / b.rows) + lift, gap.open);
  drawCut(ctx, camera, b, height * (1 - gap.end / b.rows), gap.open);
  ctx.globalCompositeOperation = "source-over";
}

/** The matching lines, white on the front wall. */
export function drawMatches(ctx: CanvasRenderingContext2D, camera: Camera, { building: b, lines, alpha }: Hit) {
  if (alpha <= 0 || b.up < 0.01) return;
  ctx.globalCompositeOperation = "lighter";
  ctx.strokeStyle = "#fff";
  ctx.beginPath();
  for (const number of lines) {
    const line = b.lines[number - 1];
    if (!line) continue;
    const y = b.height * b.up * (1 - (number - 0.5) / b.rows);
    const [start, stop] = lineEnds(line);
    const w = b.x1 - b.x0;
    camera.trace(ctx, [[b.x0 + w * start, y, b.z0], [b.x0 + w * stop, y, b.z0]]);
  }
  ctx.globalAlpha = 0.22 * alpha;
  ctx.lineWidth = 7;
  ctx.stroke();
  ctx.globalAlpha = alpha;
  ctx.lineWidth = 1.8;
  ctx.stroke();
  ctx.globalCompositeOperation = "source-over";
}

/** The number of matches on each roof, most matches first. Every building with the most also has its name. */
export function drawCounts(ctx: CanvasRenderingContext2D, camera: Camera, font: string, hits: Hit[]) {
  /** The middle of every number that is drawn, and how far it reaches to the left and to the right. */
  const places: { x: number; y: number; left: number; right: number }[] = [];
  for (const { building: b, lines, alpha, size } of hits) {
    if (size <= 0 || alpha <= 0) continue;
    camera.project((b.x0 + b.x1) / 2, b.height * b.up, (b.z0 + b.z1) / 2);
    const x = camera.x;
    const y = Math.max(20, camera.y - 24);
    let covered = false;
    for (const other of places) {
      if (x > other.x - other.left && x < other.x + other.right && Math.abs(other.y - y) < 26) covered = true;
    }
    if (covered) continue;

    const most = lines.length === hits[0].lines.length;
    const radius = (most ? 17 : 13) * size;
    ctx.globalAlpha = Math.min(1, alpha);
    ctx.strokeStyle = "rgba(234,245,255,.55)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, y + radius);
    ctx.lineTo(x, camera.y);
    ctx.stroke();
    ctx.fillStyle = most ? "#eaf5ff" : "#24334a";
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, 2 * Math.PI);
    ctx.fill();
    ctx.fillStyle = most ? DARK : "#dcebfb";
    ctx.font = `700 ${(most ? 15 : 12.5) * size}px ${font}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(String(lines.length), x, y + 0.5);
    if (!most) {
      places.push({ x, y, left: 52, right: 52 });
      continue;
    }

    ctx.font = `600 14px ${font}`;
    ctx.lineWidth = 5;
    ctx.lineJoin = "round";
    ctx.strokeStyle = "rgba(10,13,18,.85)";
    ctx.fillStyle = "#fff";
    // The name stands on the left when the right side has no room for it.
    const nameWidth = ctx.measureText(b.name).width;
    const onLeft = x + 24 + nameWidth > camera.width - 8;
    places.push({ x, y, left: onLeft ? nameWidth + 40 : 52, right: onLeft ? 52 : nameWidth + 40 });
    ctx.textAlign = onLeft ? "right" : "left";
    const nameX = onLeft ? x - 24 : x + 24;
    ctx.strokeText(b.name, nameX, y);
    ctx.fillText(b.name, nameX, y);
  }
  ctx.textAlign = "left";
}
