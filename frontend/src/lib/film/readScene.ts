import type { FilmRepo } from "./data";
import { BLUE, FAINT, WHITE, blankMarks, clamp, ease, random } from "./draw";
import { brick, codeColor, drawGround, middleX, placeStroke, pose } from "./ground";
import { drawLabels, type Label } from "./labels";
import type { Film, Scene } from "./scene";

/** The place of the light that goes over the ground and raises the files. */
const lightAt = (t: number) => -1.5 + 3 * clamp((t - 0.9) / 2.7);

/** Every file rises, line by line. */
export function readScene(film: Film, repo: FilmRepo): Scene {
  const { ctx, camera } = film;
  const goal = blankMarks(repo.lines.length);
  const tallest = [...repo.files].sort((a, b) => b.rows - a.rows).slice(0, 9);
  let total = 0;
  for (const file of repo.files) total += file.rows;

  return {
    goal,
    strokes: true,
    blend: null,
    delay: () => 0,
    total,
    fade: 1,
    progress: (t) => clamp((t - 0.9) / 2.6),
    move(t) {
      pose(film, 1, t, 1.9);
      const light = lightAt(t);
      for (const file of repo.files) {
        file.up = ease(clamp((light - file.x0) / 0.42));
        file.dim = t > 0.1 + random(file.index) * 0.7;
      }
      for (const line of repo.lines) {
        const up = line.file.up;
        let color = codeColor(line);
        if (up <= 0) color = line.file.dim ? BLUE + FAINT : BLUE;
        else if (up < 0.55) color = WHITE;
        brick(line, up);
        placeStroke(camera, goal, line.index, color);
      }
    },
    under: () => drawGround(film, repo, 1, 9),
    over(t) {
      // Once all is read, a weaker light goes on as long as the scene stays.
      const again = t > 5.2;
      const x = again ? -1.5 + 3 * (((t - 5.2) / 3.6) % 1) : lightAt(t);
      const alpha = again ? 0.4 : clamp((t - 0.6) / 0.4) * (1 - clamp((t - 3.5) / 0.3));
      if (alpha > 0) {
        ctx.beginPath();
        camera.trace(ctx, [[x, 0, -0.9], [x, 0, 0.9], [x, 0.86, 0.9], [x, 0.86, -0.9]]);
        ctx.globalAlpha = 0.13 * alpha;
        ctx.fillStyle = "#8cc8ff";
        ctx.fill();
        ctx.globalAlpha = 0.8 * alpha;
        ctx.strokeStyle = "#d9eeff";
        ctx.lineWidth = 1.2;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      const labels: Label[] = [];
      for (const file of tallest) {
        camera.project(middleX(file), file.height, file.z0);
        labels.push({ text: file.name, x: camera.x, y: camera.y - 13 });
      }
      drawLabels(film, labels, clamp((t - 3.5) / 0.5) * film.leaving);
    },
  };
}
