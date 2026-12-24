import type { CodeFile, FilmRepo, Line } from "./data";
import type { Camera } from "./camera";
import { AMBER, BLUE, GREY, clamp, ease, mix, type Marks } from "./draw";
import type { Film } from "./scene";

/** The ground, shared by the first three scenes: turn, tilt, size, shift down. */
const POSES = [
  [0, 1.571, 1, 0],
  [0, 1.36, 1, 0],
  [-0.5, 0.6, 0.86, 0.16],
  [0, 0, 1, 0],
];

export function groundSize(camera: Camera): number {
  const [, , w, h] = camera.box();
  return Math.min(w / 2.75, h / 1.85);
}

/** Moves the camera from one pose to the next. */
export function pose(film: Film, index: number, t: number, seconds: number) {
  const a = POSES[index];
  const b = POSES[index + 1];
  const k = ease(t / seconds);
  let swing = 0;
  if (index === 1) swing = k;
  if (index === 2) swing = 1 - k;
  const size = groundSize(film.camera) * mix(a[2], b[2], k);
  const yaw = mix(a[0], b[0], k) + Math.sin(film.clock * 0.35) * 0.06 * swing;
  film.camera.view(yaw, mix(a[1], b[1], k), size, size * mix(a[3], b[3], k));
}

/** The grid, and the plots of the repo as far as they are drawn. */
export function drawGround(film: Film, repo: FilmRepo | null, alpha: number, drawn: number) {
  if (alpha <= 0.01) return;
  const { g, camera } = film;
  g.lineWidth = 1;
  g.strokeStyle = "#548cff";
  g.globalAlpha = 0.1 * alpha;
  g.beginPath();
  for (let i = -10; i <= 10; i++) {
    camera.project(i * 0.16, 0, -1.1);
    g.moveTo(camera.x, camera.y);
    camera.project(i * 0.16, 0, 1.1);
    g.lineTo(camera.x, camera.y);
  }
  for (let i = -7; i <= 7; i++) {
    camera.project(-1.6, 0, i * 0.157);
    g.moveTo(camera.x, camera.y);
    camera.project(1.6, 0, i * 0.157);
    g.lineTo(camera.x, camera.y);
  }
  g.stroke();

  g.strokeStyle = "#8cc8ff";
  for (const plot of repo?.plots ?? []) {
    const v = ease(clamp((drawn - plot.depth * 0.13) / 0.5));
    if (!v) continue;
    g.globalAlpha = alpha * (plot.isFile ? 0.34 : 0.75) * v;
    const x1 = mix(plot.x0, plot.x1, v);
    const z0 = mix(plot.z1, plot.z0, v);
    g.beginPath();
    camera.trace(g, [[plot.x0, 0, plot.z1], [x1, 0, plot.z1], [x1, 0, z0], [plot.x0, 0, z0]]);
    g.stroke();
  }
  g.globalAlpha = 1;
}

/** A soft light that passes over the grid once every 3 seconds. */
export function drawLight(film: Film) {
  const { g, camera } = film;
  camera.project(mix(-2.3, 2.3, (film.clock % 3) / 3), 0, 0);
  const radius = camera.scale * 0.7;
  const glow = g.createRadialGradient(camera.x, camera.y, 0, camera.x, camera.y, radius);
  glow.addColorStop(0, "rgba(140,200,255,.22)");
  glow.addColorStop(1, "rgba(140,200,255,0)");
  g.fillStyle = glow;
  g.fillRect(camera.x - radius, camera.y - radius, radius * 2, radius * 2);
}

/** Both ends of a line of code in space: x, y, z and x, y, z. Set by brick(). */
export const ends = new Float32Array(6);

/** Puts a line on its file's plot: up 0 is flat on the plan, 1 on the front or the side of the building. */
export function brick(line: Line, up: number) {
  const file = line.file;
  const w = file.x1 - file.x0;
  const d = file.z1 - file.z0;
  const row = (line.row + 0.5) / file.rows;
  const a = 0.07 + (line.indent / 84) * 0.86;
  const b = Math.min(0.95, a + (line.length / 84) * 0.86);
  const onSide = line.inFile & 1;
  const z = file.z1 - d * (0.06 + 0.88 * row);
  ends[0] = mix(file.x0 + w * a, onSide ? file.x0 + w * 0.94 : file.x0 + w * a, up);
  ends[1] = ends[4] = (1 - row) * file.height * up;
  ends[2] = mix(z, onSide ? file.z0 + d * a : file.z0 + d * 0.06, up);
  ends[3] = mix(file.x0 + w * b, onSide ? file.x0 + w * 0.94 : file.x0 + w * b, up);
  ends[5] = mix(z, onSide ? file.z0 + d * b : file.z0 + d * 0.06, up);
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
  goal.v[i] = camera.y - y;
  goal.h[i] = 1;
  goal.c[i] = color;
}

export function codeColor(line: Line): number {
  if (!line.piece) return GREY;
  return line.piece.isClass ? AMBER : BLUE;
}

export const middleX = (file: CodeFile) => (file.x0 + file.x1) / 2;
