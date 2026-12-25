import type { FilmRepo } from "./data";
import { BLUE, blankMarks, clamp } from "./draw";
import { brick, drawGround, placeStroke, pose } from "./ground";
import { drawLabels, type Label } from "./labels";
import type { Film, Scene } from "./scene";

/** Folders and files become a plan, seen from above. */
export function copyScene(film: Film, repo: FilmRepo): Scene {
  const { camera } = film;
  const goal = blankMarks(repo.lines.length);
  return {
    goal,
    strokes: true,
    blend: 1.4,
    delay: (line) => 0.35 + (line.file.x0 + 1.3) * 0.12 + (0.18 * line.indexInFile) / line.file.filled,
    total: repo.files.length,
    fade: 1,
    progress: (t) => clamp(t / 1.5),
    move(t) {
      pose(film, 0, t, 3.2);
      for (const line of repo.lines) {
        brick(line, 0);
        placeStroke(camera, goal, line.index, BLUE);
      }
    },
    under: (t) => drawGround(film, repo, 1, t / 1.3),
    over(t) {
      // Names of the folders at the top, and of the wide ones inside them.
      const labels: Label[] = [];
      for (const plot of repo.plots) {
        if (plot.isFile || plot.depth === 0 || plot.depth > 2) continue;
        if (plot.depth === 2 && plot.x1 - plot.x0 < 0.5) continue;
        camera.project((plot.x0 + plot.x1) / 2, 0, plot.z1);
        labels.push({ text: plot.name, x: camera.x, y: camera.y + (plot.depth === 1 ? -4 : 16) });
      }
      drawLabels(film, labels, clamp((t - 1.6) / 0.6) * film.leaving);
    },
  };
}
