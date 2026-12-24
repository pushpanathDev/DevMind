import { clamp, ease, mix } from "../film/draw";
import type { Camera } from "./camera";
import { blendQuad, drawCode, drawGlow, drawInto, setCodeFont, wallQuad, type Fonts, type Quad } from "./cards";
import type { Building } from "./city";
import type { Piece } from "./pictures";

/** When the light starts to run down the code, and how long it takes. */
const LIGHT_START = 0.6;
const LIGHT_SECONDS = 1.1;
/** While the next step is waited for, a weak light passes this often. */
const AGAIN_SECONDS = 4.5;

/** A card that has grown to the whole block, with the lines that a step has read. */
export interface Reading {
  piece: Piece;
  building: Building | null;
  /** The card that grows and its code. Without them the code comes out of its building. */
  from: Quad | null;
  sheet: HTMLCanvasElement | null;
  /** It takes the place of another reading, so it is big from the start. */
  grown: boolean;
}

/** t is the time in seconds since the reading started, alpha how visible it is, still that nothing moves. */
export function drawReading(
  g: CanvasRenderingContext2D, camera: Camera, fonts: Fonts, reading: Reading, t: number, alpha: number, still: boolean,
) {
  if (alpha <= 0) return;
  const { width, height, small } = camera;
  const { rows } = reading.piece;
  const grown = reading.grown ? 1 : ease(t / 0.7);
  const from = reading.from ?? wallQuad(camera, reading.piece, reading.building);
  const quad = blendQuad(from, [0, 0, height, width, 0, height], grown);
  const x = quad[0];
  const y = Math.min(quad[1], quad[4]);
  const w = quad[3] - x;
  const h = Math.max(quad[2], quad[5]) - y;

  g.save();
  if (!reading.grown) drawGlow(g, quad, (1 - grown) * alpha);
  g.globalAlpha = alpha * (reading.from ? 1 : clamp(t / 0.15));
  const paper = g.createLinearGradient(0, y, 0, y + h);
  paper.addColorStop(0, grown < 1 ? "#1a2331" : "#121923");
  paper.addColorStop(1, "#0c1118");
  g.fillStyle = paper;
  g.beginPath();
  g.roundRect(x, y, w, h, 12 * (1 - grown));
  g.fill();
  g.strokeStyle = `rgba(160,205,255,${0.34 * (1 - grown)})`;
  g.lineWidth = 1;
  g.stroke();
  g.clip();
  if (reading.sheet && reading.from) {
    // The old code of the card keeps its size and fades.
    const [x0, top, , x1] = reading.from;
    const size = reading.from[2] - top;
    drawInto(g, reading.sheet, [x, y, y + size, x + x1 - x0, y, y + size], alpha * (1 - clamp(t / 0.3)));
  }

  const fontSize = small ? 9.4 : 13.2;
  const line = small ? 15.2 : 19;
  const margin = small ? 12 : 16;
  const space = height - margin * 2;
  const long = Math.max(0, rows.length * line - space);
  const top = long > 0 ? margin : margin + (space - rows.length * line) / 2;
  const light = (t - LIGHT_START) / LIGHT_SECONDS;
  // The code slides in. If it is longer than the block, it goes on with the light.
  const slide = (1 - ease((t - 0.25) / 0.8)) * line * (reading.grown ? 3 : 7) - long * ease(light);
  const left = small ? 38 : 66;
  const visible = clamp((t - 0.28) / 0.3) * alpha;
  setCodeFont(g, fonts, fontSize);
  g.textBaseline = "middle";

  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const middle = y + top + (i + 0.5) * line + slide;
    if (middle < y - line || middle > y + h + line) continue;
    const lit = 1 - Math.pow(1 - clamp((light - (i + 0.5) / rows.length) * 3), 4);
    if (lit > 0) {
      const glow = g.createLinearGradient(x, 0, x + w, 0);
      glow.addColorStop(0, "rgba(140,200,255,.2)");
      glow.addColorStop(0.75, "rgba(140,200,255,.05)");
      glow.addColorStop(1, "rgba(140,200,255,0)");
      g.globalAlpha = lit * alpha;
      g.fillStyle = glow;
      // A little higher than the line, so that no dark gaps are left between the lines.
      g.fillRect(x, middle - line / 2, w * lit, line + 0.5);
      g.fillStyle = "#d6ecff";
      g.fillRect(x, middle - line / 2, small ? 3 : 4, line + 0.5);
    }
    g.globalAlpha = visible * mix(0.6, 1, lit);
    g.fillStyle = lit > 0.4 ? "#8cc8ff" : "#57616f";
    g.textAlign = "right";
    if (row.number !== null) g.fillText(String(row.number), x + left - 16, middle);
    g.textAlign = "left";
    drawCode(g, row, x + left + lit * (small ? 3 : 6), middle, lit > 0.4);
  }

  // Long lines fade out at the right side.
  const side = g.createLinearGradient(x + w - 60, 0, x + w, 0);
  side.addColorStop(0, "rgba(14,20,28,0)");
  side.addColorStop(1, "rgba(14,20,28,1)");
  g.globalAlpha = visible;
  g.fillStyle = side;
  g.fillRect(x + w - 60, y, 60, h);

  if (!still) {
    const again = ((t - LIGHT_START) % AGAIN_SECONDS) / LIGHT_SECONDS;
    const way = light < 1 ? light : again;
    if (way > 0 && way < 1) {
      const beam = y + top + slide + way * rows.length * line;
      const tail = g.createLinearGradient(0, beam - 70, 0, beam);
      tail.addColorStop(0, "rgba(140,200,255,0)");
      tail.addColorStop(1, "rgba(140,200,255,.16)");
      g.globalAlpha = Math.sin(way * Math.PI) * alpha * (light < 1 ? 1 : 0.45);
      g.fillStyle = tail;
      g.fillRect(x, beam - 70, w, 70);
      g.fillStyle = "#d6ecff";
      g.fillRect(x, beam, w, 1.4);
    }
  }
  g.restore();
}
