import type { CodeFile, FilmRepo, Line } from "./data";
import type { Camera } from "./camera";
import { AMBER, BLUE, GREY, clamp, ease, mix, type Marks } from "./draw";
import type { Film } from "./scene";

/** The views of the ground. Each of the first three scenes goes from one to the next. */
const POSES = [
  { yaw: 0, tilt: 1.571, size: 1, down: 0 },
  { yaw: 0, tilt: 1.36, size: 1, down: 0 },
  { yaw: -0.5, tilt: 0.6, size: 0.86, down: 0.16 },
  { yaw: 0, tilt: 0, size: 1, down: 0 },
];

export function groundSize(camera: Camera): number {
  const { width, height } = camera.box();
  return Math.min(width / 2.75, height / 1.85);
}

/** Moves the camera from one pose to the next. */
export function pose(film: Film, index: number, t: number, seconds: number) {
  const from = POSES[index];
  const to = POSES[index + 1];
  const way = ease(t / seconds);
  let swing = 0;
  if (index === 1) swing = way;
  if (index === 2) swing = 1 - way;
  const size = groundSize(film.camera) * mix(from.size, to.size, way);
  const yaw = mix(from.yaw, to.yaw, way) + Math.sin(film.clock * 0.35) * 0.06 * swing;
  film.camera.view(yaw, mix(from.tilt, to.tilt, way), size, size * mix(from.down, to.down, way));
}

/** The grid, and the plots of the repo as far as they are drawn. */
export function drawGround(film: Film, repo: FilmRepo | null, alpha: number, drawn: number) {
  if (alpha <= 0.01) return;
  const { ctx, camera } = film;
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#548cff";
  ctx.globalAlpha = 0.1 * alpha;
  ctx.beginPath();
  for (let i = -10; i <= 10; i++) {
    camera.project(i * 0.16, 0, -1.1);
    ctx.moveTo(camera.x, camera.y);
    camera.project(i * 0.16, 0, 1.1);
    ctx.lineTo(camera.x, camera.y);
  }
  for (let i = -7; i <= 7; i++) {
    camera.project(-1.6, 0, i * 0.157);
    ctx.moveTo(camera.x, camera.y);
    camera.project(1.6, 0, i * 0.157);
    ctx.lineTo(camera.x, camera.y);
  }
  ctx.stroke();

  ctx.strokeStyle = "#8cc8ff";
  for (const plot of repo?.plots ?? []) {
    const way = ease(clamp((drawn - plot.depth * 0.13) / 0.5));
    if (!way) continue;
    ctx.globalAlpha = alpha * (plot.isFile ? 0.34 : 0.75) * way;
    const x1 = mix(plot.x0, plot.x1, way);
    const z0 = mix(plot.z1, plot.z0, way);
    ctx.beginPath();
    camera.trace(ctx, [[plot.x0, 0, plot.z1], [x1, 0, plot.z1], [x1, 0, z0], [plot.x0, 0, z0]]);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

/** A soft light that passes over the grid once every 3 seconds. */
export function drawLight(film: Film) {
  const { ctx, camera } = film;
  camera.project(mix(-2.3, 2.3, (film.clock % 3) / 3), 0, 0);
  const radius = camera.scale * 0.7;
  const glow = ctx.createRadialGradient(camera.x, camera.y, 0, camera.x, camera.y, radius);
  glow.addColorStop(0, "rgba(140,200,255,.22)");
  glow.addColorStop(1, "rgba(140,200,255,0)");
  ctx.fillStyle = glow;
  ctx.fillRect(camera.x - radius, camera.y - radius, radius * 2, radius * 2);
}

/** The longest line of code that fits on a plot, the same as in search/buildings.ts. */
const COLUMNS = 84;

/**
 * Both ends of a line of code in space: x, y, z and x, y, z. Set by brick() and read by placeStroke().
 * Shared by all lines: a new list for every line would be thousands of objects in each frame.
 */
export const ends = new Float32Array(6);

/** Puts a line on its file's plot: up 0 is flat on the plan, 1 on the front or the side of the building. */
export function brick(line: Line, up: number) {
  const file = line.file;
  const w = file.x1 - file.x0;
  const d = file.z1 - file.z0;
  const row = (line.row + 0.5) / file.rows;
  // Where the line starts and stops, as a share of the plot.
  const start = 0.07 + (line.indent / COLUMNS) * 0.86;
  const stop = Math.min(0.95, start + (line.length / COLUMNS) * 0.86);
  // Every second line is on the side wall.
  const onSide = line.indexInFile % 2 === 1;
  const z = file.z1 - d * (0.06 + 0.88 * row);
  ends[0] = mix(file.x0 + w * start, onSide ? file.x0 + w * 0.94 : file.x0 + w * start, up);
  ends[1] = ends[4] = (1 - row) * file.height * up;
  ends[2] = mix(z, onSide ? file.z0 + d * start : file.z0 + d * 0.06, up);
  ends[3] = mix(file.x0 + w * stop, onSide ? file.x0 + w * 0.94 : file.x0 + w * stop, up);
  ends[5] = mix(z, onSide ? file.z0 + d * stop : file.z0 + d * 0.06, up);
}

/** Sets the mark of a line to the two ends as the camera sees them. */
export function placeStroke(camera: Camera, goal: Marks, i: number, color: number) {
  camera.project(ends[0], ends[1], ends[2]);
  const x = camera.x;
  const y = camera.y;
  camera.project(ends[3], ends[4], ends[5]);
  goal.x[i] = x;
  goal.y[i] = y;
  goal.w[i] = camera.x - x;
  goal.rise[i] = camera.y - y;
  goal.h[i] = 1;
  goal.color[i] = color;
}

export function codeColor(line: Line): number {
  if (!line.piece) return GREY;
  return line.piece.isClass ? AMBER : BLUE;
}

export const middleX = (file: CodeFile) => (file.x0 + file.x1) / 2;
