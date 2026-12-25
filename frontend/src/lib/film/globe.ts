import type { FilmRepo, Line, Piece, Vector } from "./data";
import { BLUE, COLORS, FAINT, FULL_TURN, GOLDEN, GREY, GROUP_COLORS, mix, type Marks } from "./draw";
import type { Film } from "./scene";

/** One frame moves the globe by at most this many seconds, also when it was not on the screen for a while. */
const LONGEST_FRAME = 0.05;
/** A point stops at this angle, counted from the far side: in front and to the right. */
const FRONT_ANGLE = 2.25;
/** The part of its distance from the axis that points to the viewer there: -cos(FRONT_ANGLE). */
const TOWARDS_VIEWER = 0.63;
/** While no point is shown the globe turns by this angle in a second, and has this tilt. */
const TURN_SPEED = 0.24;
const REST_TILT = 0.26;
/** With fewer pieces than this they do not look like a globe, so the loose lines form its surface. */
const FEW_PIECES = 120;
/** The surface gets at most this many of the loose lines. */
const MOST_SURFACE_LINES = 1400;

/** The camera of the last two scenes, which turns round the globe. */
export interface Globe {
  yaw: number;
  tilt: number;
  left: number;
  /** Clock time of the last frame, and the seconds since then. */
  last: number;
  dt: number;
}

/** Turns slowly, or brings a point to the front, near the right edge. */
export function turnGlobe(film: Film, point: Vector | null) {
  const { globe, camera } = film;
  const { width, height } = camera.box();
  globe.dt = Math.min(LONGEST_FRAME, Math.max(0, film.clock - globe.last));
  globe.last = film.clock;
  // Every frame goes a part of the way that is left, so the globe slows down near the end.
  if (point) {
    const way = film.still ? 1 : Math.min(1, globe.dt * 3);
    let turn = Math.atan2(point[0], point[2]) - FRONT_ANGLE - camera.turnX - globe.yaw;
    // The shorter way round.
    turn -= Math.round(turn / FULL_TURN) * FULL_TURN;
    // This tilt puts the point a little (0.08) above the middle of the globe.
    const tilt = Math.atan2(point[1] - 0.08, Math.hypot(point[0], point[2]) * TOWARDS_VIEWER);
    globe.yaw += turn * way;
    globe.tilt += (Math.max(-1.1, Math.min(1.1, tilt)) - globe.tilt) * way;
    globe.left += (width * (camera.width < 700 ? 0.12 : 0.07) - globe.left) * way;
  } else {
    const way = film.still ? 1 : Math.min(1, globe.dt * 1.5);
    globe.yaw += globe.dt * TURN_SPEED;
    globe.tilt += (REST_TILT - globe.tilt) * way;
    globe.left -= globe.left * way;
  }
  // The globe is 2 units wide, so there is a little room around it.
  camera.view(globe.yaw, globe.tilt, Math.min(width / 2.3, height / 2.12), 0, globe.left);
}

/**
 * Puts the lines of a piece around the point the camera has just projected.
 * The golden angle spreads the dots evenly, like seeds in a sunflower.
 */
export function placeDots(film: Film, goal: Marks, piece: Piece, spread: number, color: number) {
  const { camera } = film;
  piece.px = camera.x;
  piece.py = camera.y;
  piece.depth = camera.depth;
  const size = 1.25 * camera.size;
  for (const line of piece.lines) {
    const radius = spread * camera.size * Math.sqrt(line.indexInPiece + 0.5);
    const angle = line.indexInPiece * GOLDEN;
    const i = line.index;
    goal.x[i] = piece.px + Math.cos(angle) * radius;
    goal.y[i] = piece.py + Math.sin(angle) * radius;
    goal.w[i] = goal.h[i] = size;
    goal.rise[i] = 0;
    goal.color[i] = color;
  }
}

/** Far pieces are faint. */
export const colorByDepth = (film: Film, color: number) => color + (film.camera.depth > 0.2 ? FAINT : 0);

/** Lines outside every function shrink into the middle. */
export function hideLooseLines(film: Film, repo: FilmRepo, goal: Marks) {
  for (const line of repo.lines) {
    if (line.piece) continue;
    const i = line.index;
    goal.x[i] = film.camera.midX;
    goal.y[i] = film.camera.midY;
    goal.w[i] = goal.h[i] = goal.rise[i] = 0;
    goal.color[i] = GREY + FAINT;
  }
}

/** In a small repo the lines outside every function become the surface of the globe. The others stay hidden. */
export function placeLooseLines(film: Film, repo: FilmRepo, goal: Marks, radius: number, loose: Line[]) {
  hideLooseLines(film, repo, goal);
  if (repo.pieces.length >= FEW_PIECES) return;
  const { camera } = film;
  const step = Math.max(1, Math.ceil(loose.length / MOST_SURFACE_LINES));
  const count = Math.ceil(loose.length / step);
  for (let n = 0; n < count; n++) {
    const y = 1 - (2 * (n + 0.5)) / count;
    const around = Math.sqrt(1 - y * y);
    const angle = n * GOLDEN;
    camera.project(Math.cos(angle) * around * radius, y * radius, Math.sin(angle) * around * radius);
    const i = loose[n * step].index;
    goal.x[i] = camera.x;
    goal.y[i] = camera.y;
    goal.w[i] = goal.h[i] = 1.8 * camera.size;
    goal.color[i] = colorByDepth(film, BLUE);
  }
}

/** A thin line from the middle to every piece, in the colour of the piece. */
export function drawArrows(film: Film, repo: FilmRepo, alpha: number, reach: number) {
  const { ctx } = film;
  const { midX, midY } = film.camera;
  ctx.lineWidth = 1;
  ctx.globalAlpha = alpha;
  for (const color of [BLUE, ...GROUP_COLORS]) {
    ctx.strokeStyle = COLORS[color];
    ctx.beginPath();
    for (const piece of repo.pieces) {
      if (piece.color !== color) continue;
      ctx.moveTo(midX, midY);
      ctx.lineTo(mix(midX, piece.px, reach), mix(midY, piece.py, reach));
    }
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}
