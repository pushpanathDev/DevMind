import type { FilmRepo, Piece, Vector } from "./data";
import { BLUE, FAINT, GOLDEN, GREY, GROUPS, COLORS, mix, type Marks } from "./draw";
import type { Film } from "./scene";

/** The camera of the last two scenes, which turns round the globe. */
export interface Globe {
  yaw: number;
  pitch: number;
  left: number;
  /** Clock time of the last picture, and the seconds since then. */
  last: number;
  dt: number;
}

/** Turns slowly, or brings a point to the front, near the right edge. */
export function turnGlobe(film: Film, point: Vector | null) {
  const { globe, camera } = film;
  globe.dt = Math.min(0.05, Math.max(0, film.clock - globe.last));
  globe.last = film.clock;
  if (point) {
    const k = film.still ? 1 : Math.min(1, globe.dt * 3);
    let turn = Math.atan2(point[0], point[2]) - 2.25 - camera.turnX - globe.yaw;
    turn -= Math.round(turn / 6.2832) * 6.2832;
    const pitch = Math.atan2(point[1] - 0.08, Math.hypot(point[0], point[2]) * 0.63);
    globe.yaw += turn * k;
    globe.pitch += (Math.max(-1.1, Math.min(1.1, pitch)) - globe.pitch) * k;
    globe.left += (camera.box()[2] * (camera.width < 700 ? 0.12 : 0.07) - globe.left) * k;
  } else {
    const k = film.still ? 1 : Math.min(1, globe.dt * 1.5);
    globe.yaw += globe.dt * 0.24;
    globe.pitch += (0.26 - globe.pitch) * k;
    globe.left -= globe.left * k;
  }
  const [, , w, h] = camera.box();
  camera.view(globe.yaw, globe.pitch, Math.min(w / 2.3, h / 2.12), 0, globe.left);
}

/** Puts the lines of a piece around the point the camera has just projected. */
export function placeDots(film: Film, goal: Marks, piece: Piece, spread: number, color: number) {
  const { camera } = film;
  piece.px = camera.x;
  piece.py = camera.y;
  piece.depth = camera.depth;
  const size = 1.25 * camera.size;
  for (const line of piece.lines) {
    const r = spread * camera.size * Math.sqrt(line.inPiece + 0.5);
    const a = line.inPiece * GOLDEN;
    const i = line.index;
    goal.x[i] = piece.px + Math.cos(a) * r;
    goal.y[i] = piece.py + Math.sin(a) * r;
    goal.w[i] = goal.h[i] = size;
    goal.v[i] = 0;
    goal.c[i] = color;
  }
}

/** Far pieces are faint. */
export const byDepth = (film: Film, color: number) => color + (film.camera.depth > 0.2 ? FAINT : 0);

/** Lines outside every function shrink into the middle. */
export function restToCentre(film: Film, repo: FilmRepo, goal: Marks) {
  for (const line of repo.lines) {
    if (line.piece) continue;
    const i = line.index;
    goal.x[i] = film.camera.midX;
    goal.y[i] = film.camera.midY;
    goal.w[i] = goal.h[i] = goal.v[i] = 0;
    goal.c[i] = GREY + FAINT;
  }
}

/** A thin line from the middle to every piece, in the colour of the piece. */
export function drawArrows(film: Film, repo: FilmRepo, alpha: number, reach: number) {
  const { g } = film;
  const { midX, midY } = film.camera;
  g.lineWidth = 1;
  g.globalAlpha = alpha;
  for (const color of [BLUE, ...GROUPS]) {
    g.strokeStyle = COLORS[color];
    g.beginPath();
    for (const piece of repo.pieces) {
      if (piece.color !== color) continue;
      g.moveTo(midX, midY);
      g.lineTo(mix(midX, piece.px, reach), mix(midY, piece.py, reach));
    }
    g.stroke();
  }
  g.globalAlpha = 1;
}
