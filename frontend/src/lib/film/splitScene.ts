import type { CodeFile, FilmRepo, Piece } from "./data";
import { FAINT, GREY, blankMarks, clamp, cycle, ease, mix, random } from "./draw";
import { brick, codeColor, drawGround, ends, groundSize, placeStroke, pose } from "./ground";
import { UNITS, type Film, type Scene } from "./scene";

/**
 * The camera walks round to the front while every function leaves its building and takes its place on a sheet.
 * Buildings unload from left to right into columns from left to right, so paths hardly cross.
 */
export function splitScene(film: Film, repo: FilmRepo): Scene {
  const { ctx, camera } = film;
  const goal = blankMarks(repo.lines.length);
  const { width, height } = camera.box();
  const size = groundSize(camera);
  const wide = (width / size) * 0.99;
  const high = (height / size) * 0.99;

  const order: Piece[] = [];
  // From left to right, and at the same place the far file first.
  const fromLeft = [...repo.files].sort((a, b) => {
    const difference = a.x0 + a.x1 - (b.x0 + b.x1);
    if (difference !== 0) return difference;
    return b.z0 - a.z0;
  });
  for (const file of fromLeft) order.push(...file.pieces);

  const rows = Math.max(1, Math.round(Math.sqrt((order.length * high) / wide)));
  const columns = Math.max(1, Math.ceil(order.length / rows));
  const cardWidth = wide / columns;
  const cardHeight = high / rows;
  for (let i = 0; i < order.length; i++) {
    const piece = order[i];
    piece.cardX = -wide / 2 + (Math.floor(i / rows) + 0.5) * cardWidth;
    piece.cardY = high / 2 - ((i % rows) + 0.5) * cardHeight;
    piece.leaves = 0.35 + (piece.cardX / wide + 0.5) * 1.7 + (0.3 * piece.firstRow) / piece.file.rows + random(piece.index) * 0.12;
  }

  const biggest = repo.files
    .filter((file) => file.pieces.length > 0)
    .sort((a, b) => b.pieces.length - a.pieces.length)
    .slice(0, 4);
  /** The file whose cards are lit. */
  let lit: CodeFile | null = null;

  return {
    goal,
    strokes: true,
    blend: null,
    delay: () => 0,
    total: repo.pieces.length,
    fade: 1,
    progress: (t) => clamp((t - 0.7) / 2.9),
    move(t) {
      pose(film, 2, t, 2.5);
      const [example, visible] = cycle(t, 3.7, 1.7, biggest.length);
      lit = example < 0 || visible < 0.5 ? null : biggest[example];
      for (const piece of repo.pieces) piece.arrived = ease((t - piece.leaves) / 1.25);

      for (const line of repo.lines) {
        brick(line, 1);
        const piece = line.piece;
        if (!piece) {
          // Lines outside every function sink and shrink.
          const gone = ease((t - 0.1 - random(line.file.index) * 0.3) / 0.9);
          const x = (ends[0] + ends[3]) / 2;
          const z = (ends[2] + ends[5]) / 2;
          ends[0] = mix(ends[0], x, gone);
          ends[3] = mix(ends[3], x, gone);
          ends[2] = mix(ends[2], z, gone);
          ends[5] = mix(ends[5], z, gone);
          ends[1] = ends[4] = ends[1] * (1 - gone);
          placeStroke(camera, goal, line.index, GREY);
          if (gone === 1) goal.w[line.index] = goal.rise[line.index] = 0;
          continue;
        }

        const way = piece.arrived;
        const lift = Math.sin(way * Math.PI);
        const rowHeight = Math.min(cardHeight * 0.105, (cardHeight * 0.76) / piece.lines.length);
        const letterWidth = (cardWidth * 0.74) / 82;
        const x = piece.cardX - cardWidth * 0.37 + (line.indent - piece.indent) * letterWidth;
        const y = piece.cardY + cardHeight * 0.37 - (line.indexInPiece + 0.5) * rowHeight;
        const right = Math.min(piece.cardX + cardWidth * 0.4, x + Math.max(line.length, 3) * letterWidth);
        ends[0] = mix(ends[0], x, way);
        ends[3] = mix(ends[3], right, way);
        ends[1] = ends[4] = mix(ends[1], y, way) + lift * 0.12;
        ends[2] = mix(ends[2], 0, way) - lift * 0.3;
        ends[5] = mix(ends[5], 0, way) - lift * 0.3;
        const color = codeColor(line);
        placeStroke(camera, goal, line.index, lit && lit !== piece.file ? color + FAINT : color);
      }
    },
    under(t) {
      drawGround(film, repo, 1 - ease(t / 2.2), 9);
      // The cards, first the dark ones and then those of the lit file.
      for (const isLit of [false, true]) {
        ctx.beginPath();
        for (const piece of repo.pieces) {
          const way = clamp((piece.arrived - 0.7) / 0.3);
          if (way <= 0 || (lit === piece.file) !== isLit) continue;
          const halfWidth = cardWidth * 0.46 * way;
          const halfHeight = cardHeight * 0.46 * way;
          camera.project(piece.cardX - halfWidth, piece.cardY + halfHeight, 0);
          const x = camera.x;
          const y = camera.y;
          camera.project(piece.cardX + halfWidth, piece.cardY - halfHeight, 0);
          ctx.roundRect(x, y, Math.max(1, camera.x - x), Math.max(1, camera.y - y), 3);
        }
        ctx.globalAlpha = film.leaving;
        ctx.fillStyle = isLit ? "#223247" : "#141820";
        ctx.fill();
        ctx.globalAlpha = 1;
      }
    },
    over(t) {
      if (lit) film.say(`${lit.name} gave ${lit.pieces.length} of them`);
      else if (t > 0.1) film.say(UNITS[2]);
    },
  };
}
