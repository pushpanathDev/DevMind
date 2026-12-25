import type { FilmRepo, Vector } from "./data";
import { BLUE, COLORS, FAINT, FULL_TURN, GOLDEN, GROUP_COLORS, blankMarks, clamp, cycle, ease, mix, random } from "./draw";
import { colorByDepth, drawArrows, hideLooseLines, placeDots, turnGlobe } from "./globe";
import { drawGlobeNames, type NameMemory } from "./labels";
import { UNITS, type Film, type Scene } from "./scene";

/** The arrows can swing from here on. Without the directions the time of the scene stops here. */
export const SWING_START = 1.5;

/** The sheet curls into a ball first, then every arrow swings to where its meaning points. */
export function learnScene(film: Film, repo: FilmRepo): Scene {
  const { ctx, camera, globe } = film;
  const goal = blankMarks(repo.lines.length);
  const memory: NameMemory = { first: null, y: new Map() };
  let example = -1;
  let visible = 0;

  // The sheet of cards, wrapped round a ball.
  let wide = 0;
  let high = 0;
  for (const piece of repo.pieces) {
    wide = Math.max(wide, Math.abs(piece.cardX));
    high = Math.max(high, Math.abs(piece.cardY));
  }
  for (const piece of repo.pieces) {
    const a = (piece.cardX / (wide || 1)) * 2.9;
    const b = (piece.cardY / (high || 1)) * 1.3;
    piece.start = [Math.sin(a) * Math.cos(b), Math.sin(b), -Math.cos(a) * Math.cos(b)];
    piece.reach = 0.72 + 0.28 * random(piece.index + 5);
  }

  const scene: Scene = {
    goal,
    strokes: false,
    blend: 1.5,
    delay: (line) => (line.piece ? random(line.piece.index) * 0.2 : 0),
    total: repo.pieces.length,
    fade: 1,
    progress(t) {
      // A repo with very few functions never gets directions: its ball is the end picture.
      if (!repo.hasDirections) return film.ready ? 1 : 0;
      return clamp((t - 1.4) / 1.9);
    },
    enter() {
      globe.yaw = globe.tilt = globe.left = 0;
      film.lit = 0;
      film.waited = false;
    },
    move(t) {
      const way = ease((t - SWING_START) / 2.1);
      [example, visible] = cycle(t, 3.9, 3.45, repo.near.length);
      visible *= film.leaving;
      const shown = example < 0 ? null : repo.pieces[repo.near[example][0]];
      turnGlobe(film, shown && shown.direction);

      // In the wait the lit share of the dots follows the backend.
      if (!repo.hasDirections) film.waited = true;
      let share = 1;
      if (!repo.hasDirections && !film.ready) share = film.learned?.total ? film.learned.done / film.learned.total : 0;
      film.lit += (share - film.lit) * (film.still ? 1 : Math.min(1, globe.dt * 2.5));

      for (const piece of repo.pieces) {
        const to: Vector = piece.direction ?? piece.start;
        const x = mix(piece.start[0], to[0], way);
        const y = mix(piece.start[1], to[1], way);
        const z = mix(piece.start[2], to[2], way);
        const r = piece.reach / (Math.hypot(x, y, z) || 1);
        camera.project(x * r, y * r, z * r);

        const inGroupColor = repo.hasDirections && (!film.waited || way > random(piece.index + 9) * 0.9);
        piece.color = inGroupColor ? GROUP_COLORS[piece.group] : BLUE;
        // Multiples of the golden angle spread the lit pieces evenly.
        const isLit = ((piece.index * GOLDEN) / FULL_TURN) % 1 < film.lit;
        const color = inGroupColor ? colorByDepth(film, piece.color) : BLUE + (isLit ? 0 : FAINT);
        placeDots(film, goal, piece, 0.62, color);
      }
      hideLooseLines(film, repo, goal);
      scene.fade = 1 - 0.66 * visible;
    },
    under(_t, age) {
      const reach = ease(age - 0.8);
      if (reach) drawArrows(film, repo, 0.2 * reach * scene.fade, reach);
    },
    over() {
      if (!repo.hasDirections) {
        film.say(film.ready ? "pieces you can now search by meaning" : "pieces learned so far");
        return;
      }
      if (example < 0) {
        film.say(UNITS[3]);
        return;
      }
      const [number, alike] = repo.near[example];
      const piece = repo.pieces[number];
      const most = alike[0][1];
      const least = alike[alike.length - 1][1];
      const others = alike.map(([other]) => repo.pieces[other]);

      ctx.lineCap = "round";
      for (let i = 0; i < others.length; i++) {
        const other = others[i];
        ctx.globalAlpha = visible * 0.8;
        ctx.strokeStyle = COLORS[GROUP_COLORS[other.group]];
        ctx.lineWidth = 1.2 + 3.4 * clamp((alike[i][1] - least) / (most - least + 0.02));
        ctx.beginPath();
        ctx.moveTo(camera.midX, camera.midY);
        ctx.lineTo(other.px, other.py);
        ctx.stroke();
      }
      ctx.globalAlpha = visible;
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(camera.midX, camera.midY);
      ctx.lineTo(piece.px, piece.py);
      ctx.stroke();
      ctx.lineCap = "butt";

      drawGlobeNames(film, memory, piece, others, visible);
      film.say(`${piece.name} and the code most like it. Thicker means more alike.`);
    },
  };
  return scene;
}
