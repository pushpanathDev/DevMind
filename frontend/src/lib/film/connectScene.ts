import type { FilmRepo, Piece } from "./data";
import { COLORS, GROUP_COLORS, blankMarks, clamp, cycle, ease, mix } from "./draw";
import { colorByDepth, drawArrows, hideLooseLines, placeDots, turnGlobe } from "./globe";
import { drawGlobeNames, type NameMemory } from "./labels";
import { UNITS, type Film, type Scene } from "./scene";

/** The four points of a curve: x, y, x, y, … */
type Wire = number[];

/** The point of a curve at t, from 0 to 1. */
function pointOn(wire: Wire, t: number): [number, number] {
  const u = 1 - t;
  const a = u * u * u;
  const b = 3 * u * u * t;
  const c = 3 * u * t * t;
  const d = t * t * t;
  return [a * wire[0] + b * wire[2] + c * wire[4] + d * wire[6], a * wire[1] + b * wire[3] + c * wire[5] + d * wire[7]];
}

function traceWire(g: CanvasRenderingContext2D, wire: Wire) {
  g.moveTo(wire[0], wire[1]);
  g.bezierCurveTo(wire[2], wire[3], wire[4], wire[5], wire[6], wire[7]);
}

/** The pieces spread over a globe, and the calls between them run through its middle. */
export function connectScene(film: Film, repo: FilmRepo): Scene {
  const { g, camera } = film;
  const goal = blankMarks(repo.lines.length);
  const memory: NameMemory = { first: null, y: new Map() };
  let main: Piece | null = null;
  let visible = 0;
  let radius = 1;

  const project = (piece: Piece, factor: number) => {
    const [x, y, z] = piece.place ?? piece.start;
    camera.project(x * factor * radius, y * factor * radius, z * factor * radius);
  };
  /** From one piece to another, bent towards the middle of the globe. */
  const wireBetween = (from: Piece, to: Piece): Wire => {
    project(from, 0.38);
    const x = camera.x;
    const y = camera.y;
    project(to, 0.38);
    return [from.px, from.py, x, y, camera.x, camera.y, to.px, to.py];
  };
  /** The pieces that one piece calls, each once. */
  const calledBy = (caller: Piece): Piece[] => {
    const called: Piece[] = [];
    for (const [from, to] of repo.calls) {
      const piece = repo.pieces[to];
      if (from === caller.index && to !== from && !called.includes(piece)) called.push(piece);
    }
    return called;
  };

  const drawCore = (t: number, alpha: number) => {
    const { midX, midY, scale } = camera;
    const r = scale * 0.62 * (1 + 0.07 * Math.sin(film.clock * 2.4));
    const glow = g.createRadialGradient(midX, midY, 0, midX, midY, r);
    glow.addColorStop(0, `rgba(235,246,255,${0.95 * alpha})`);
    glow.addColorStop(0.07, `rgba(140,200,255,${0.6 * alpha})`);
    glow.addColorStop(0.3, `rgba(84,140,255,${0.17 * alpha})`);
    glow.addColorStop(1, "rgba(84,140,255,0)");
    g.fillStyle = glow;
    g.fillRect(midX - r, midY - r, 2 * r, 2 * r);

    const wave = (t - 4) / 1.3;
    if (wave <= 0 || wave >= 1) return;
    g.globalAlpha = (1 - wave) * 0.7;
    g.strokeStyle = "#d9eeff";
    g.lineWidth = 2;
    g.beginPath();
    g.arc(midX, midY, scale * (0.1 + 1.5 * ease(wave)), 0, 2 * Math.PI);
    g.stroke();
  };

  /** Neighbours by meaning, the far half first. */
  const drawNet = (alpha: number) => {
    g.lineWidth = 0.7;
    g.strokeStyle = "#8cc8ff";
    for (const back of [true, false]) {
      g.globalAlpha = alpha * (back ? 0.12 : 0.3);
      g.beginPath();
      for (const [i, j] of repo.net) {
        const from = repo.pieces[i];
        const to = repo.pieces[j];
        const isBack = from.depth > 0.12;
        if (isBack !== back) continue;
        g.moveTo(from.px, from.py);
        g.lineTo(to.px, to.py);
      }
      g.stroke();
    }
  };

  /** The calls grow one after another; then lights run along every fifth of them. */
  const drawCalls = (t: number) => {
    const byGroup = new Map<number, { wire: Wire; grown: number }[]>();
    const count = repo.calls.length;
    for (let i = 0; i < count; i++) {
      const grown = ease(t - 1.1 - (i / count) * 1.9);
      if (grown <= 0) continue;
      const from = repo.pieces[repo.calls[i][0]];
      const wire = wireBetween(from, repo.pieces[repo.calls[i][1]]);
      if (!byGroup.has(from.group)) byGroup.set(from.group, []);
      byGroup.get(from.group)?.push({ wire, grown });

      let light = -1;
      if (grown < 1) light = grown;
      else if (i % 5 === 0) light = (film.clock * 0.38 + i * 0.137) % 1;
      if (light < 0) continue;
      const [x, y] = pointOn(wire, light);
      g.globalAlpha = 0.9 * scene.fade * (grown < 1 ? 1 : Math.sin(light * Math.PI));
      g.fillStyle = "#fff";
      g.beginPath();
      g.arc(x, y, 1.5, 0, 2 * Math.PI);
      g.fill();
    }

    g.lineWidth = 0.9;
    g.globalAlpha = 0.3 * scene.fade;
    for (const [group, wires] of byGroup) {
      g.strokeStyle = COLORS[GROUP_COLORS[group]];
      g.beginPath();
      for (const { wire, grown } of wires) {
        if (grown === 1) {
          traceWire(g, wire);
          continue;
        }
        g.moveTo(wire[0], wire[1]);
        for (let i = 1; i <= 14; i++) g.lineTo(...pointOn(wire, (grown * i) / 14));
      }
      g.stroke();
    }
    g.globalAlpha = 1;
  };

  const scene: Scene = {
    goal,
    strokes: false,
    blend: 1.3,
    delay: () => 0,
    total: repo.calls.length,
    fade: 1,
    progress: (t) => clamp((t - 1) / 2.8),
    move(t) {
      const [example, howVisible] = cycle(t, 5.4, 3.8, repo.chain.length);
      visible = howVisible;
      main = example < 0 ? null : repo.pieces[repo.chain[example]];
      turnGlobe(film, main && main.place);
      radius = mix(0.86, 1, ease(t / 1.6)) + 0.06 * Math.sin(clamp((t - 1.1) / 1.5) * Math.PI);
      for (const piece of repo.pieces) {
        project(piece, 1);
        piece.color = GROUP_COLORS[piece.group];
        placeDots(film, goal, piece, 0.6, colorByDepth(film, piece.color));
      }
      hideLooseLines(film, repo, goal);
      scene.fade = 1 - 0.6 * visible;
    },
    under(t) {
      // The arrows of the scene before fade out.
      if (t < 0.9) drawArrows(film, repo, 0.2 * (1 - t / 0.9), 1);
      const alpha = clamp((t - 0.5) / 1.2);
      if (!alpha) return;
      drawCore(t, alpha);
      drawNet(alpha * scene.fade);
      drawCalls(t);
    },
    over() {
      if (!main) {
        film.say(UNITS[4]);
        return;
      }
      const called = calledBy(main);
      const few = called.slice(0, 6);
      for (let i = 0; i < few.length; i++) {
        const wire = wireBetween(main, few[i]);
        g.globalAlpha = visible;
        g.strokeStyle = COLORS[GROUP_COLORS[few[i].group]];
        g.lineWidth = 2.6;
        g.beginPath();
        traceWire(g, wire);
        g.stroke();
        g.fillStyle = "#fff";
        for (let j = 0; j < 3; j++) {
          const [x, y] = pointOn(wire, (film.clock * 0.55 + j / 3 + i * 0.1) % 1);
          g.beginPath();
          g.arc(x, y, 2.6, 0, 2 * Math.PI);
          g.fill();
        }
      }
      drawGlobeNames(film, memory, main, few, visible);
      film.say(`Following the calls: ${main.name} calls ${called.length} ${called.length === 1 ? "function" : "functions"}`);
    },
  };
  return scene;
}
