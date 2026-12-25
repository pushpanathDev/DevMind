import { clamp, ease, mix } from "../film/draw";
import type { Camera } from "./camera";
import { blendQuad, drawCode, drawGlow, drawInto, setCodeFont, wallQuad, type Fonts, type Quad } from "./cards";
import type { Building } from "./city";
import type { CodeRow, Piece } from "./pictures";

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

/** The part of the canvas that the card covers now. */
interface Area {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The lines and where they are now. */
interface CodeView {
  rows: CodeRow[];
  small: boolean;
  rowHeight: number;
  /** The top of the first line when it is in its place, and how far it is from there. */
  top: number;
  slide: number;
  /** How far the light has come down the code: 1 is the end. */
  light: number;
}

/** The dark paper, and on it the old code of a card that grows. Nothing after it is drawn outside of the paper. */
function drawPaper(g: CanvasRenderingContext2D, area: Area, reading: Reading, way: number, t: number, alpha: number) {
  const { x, y, width, height } = area;
  g.globalAlpha = alpha * (reading.from ? 1 : clamp(t / 0.15));
  const paper = g.createLinearGradient(0, y, 0, y + height);
  paper.addColorStop(0, way < 1 ? "#1a2331" : "#121923");
  paper.addColorStop(1, "#0c1118");
  g.fillStyle = paper;
  g.beginPath();
  g.roundRect(x, y, width, height, 12 * (1 - way));
  g.fill();
  g.strokeStyle = `rgba(160,205,255,${0.34 * (1 - way)})`;
  g.lineWidth = 1;
  g.stroke();
  g.clip();
  if (!reading.sheet || !reading.from) return;
  // The old code of the card keeps its size and fades.
  const { left, leftTop, leftBottom, right } = reading.from;
  const bottom = y + (leftBottom - leftTop);
  const place = { left: x, leftTop: y, leftBottom: bottom, right: x + right - left, rightTop: y, rightBottom: bottom };
  drawInto(g, reading.sheet, place, alpha * (1 - clamp(t / 0.3)));
}

/** The lines of code. Each one lights up when the light gets to it, and stays lit. */
function drawRows(g: CanvasRenderingContext2D, fonts: Fonts, area: Area, code: CodeView, t: number, alpha: number) {
  const { x, y, width, height } = area;
  const { rows, small, rowHeight, top, slide, light } = code;
  const left = small ? 38 : 66;
  const visible = clamp((t - 0.28) / 0.3) * alpha;
  setCodeFont(g, fonts, small ? 9.4 : 13.2);
  g.textBaseline = "middle";

  for (let i = 0; i < rows.length; i++) {
    const row = rows[i];
    const middle = top + (i + 0.5) * rowHeight + slide;
    if (middle < y - rowHeight || middle > y + height + rowHeight) continue;
    const place = (i + 0.5) / rows.length;
    const since = clamp((light - place) * 3);
    // Quick at first, then slow.
    const lit = 1 - Math.pow(1 - since, 4);
    if (lit > 0) {
      const glow = g.createLinearGradient(x, 0, x + width, 0);
      glow.addColorStop(0, "rgba(140,200,255,.2)");
      glow.addColorStop(0.75, "rgba(140,200,255,.05)");
      glow.addColorStop(1, "rgba(140,200,255,0)");
      g.globalAlpha = lit * alpha;
      g.fillStyle = glow;
      // A little higher than the line, so that no dark gaps are left between the lines.
      g.fillRect(x, middle - rowHeight / 2, width * lit, rowHeight + 0.5);
      g.fillStyle = "#d6ecff";
      g.fillRect(x, middle - rowHeight / 2, small ? 3 : 4, rowHeight + 0.5);
    }
    g.globalAlpha = visible * mix(0.6, 1, lit);
    g.fillStyle = lit > 0.4 ? "#8cc8ff" : "#57616f";
    g.textAlign = "right";
    if (row.number !== null) g.fillText(String(row.number), x + left - 16, middle);
    g.textAlign = "left";
    drawCode(g, row, x + left + lit * (small ? 3 : 6), middle, lit > 0.4);
  }

  // Long lines fade out at the right side.
  const side = g.createLinearGradient(x + width - 60, 0, x + width, 0);
  side.addColorStop(0, "rgba(14,20,28,0)");
  side.addColorStop(1, "rgba(14,20,28,1)");
  g.globalAlpha = visible;
  g.fillStyle = side;
  g.fillRect(x + width - 60, y, 60, height);
}

/** The light that runs down the code: once bright, then again and again but weaker. */
function drawBeam(g: CanvasRenderingContext2D, { x, width }: Area, code: CodeView, t: number, alpha: number) {
  const { rows, rowHeight, top, slide, light } = code;
  const again = ((t - LIGHT_START) % AGAIN_SECONDS) / LIGHT_SECONDS;
  const way = light < 1 ? light : again;
  if (way <= 0 || way >= 1) return;
  const beam = top + slide + way * rows.length * rowHeight;
  const tail = g.createLinearGradient(0, beam - 70, 0, beam);
  tail.addColorStop(0, "rgba(140,200,255,0)");
  tail.addColorStop(1, "rgba(140,200,255,.16)");
  g.globalAlpha = Math.sin(way * Math.PI) * alpha * (light < 1 ? 1 : 0.45);
  g.fillStyle = tail;
  g.fillRect(x, beam - 70, width, 70);
  g.fillStyle = "#d6ecff";
  g.fillRect(x, beam, width, 1.4);
}

/** t is the time in seconds since the reading started, alpha how visible it is, still that nothing moves. */
export function drawReading(
  g: CanvasRenderingContext2D, camera: Camera, fonts: Fonts, reading: Reading, t: number, alpha: number, still: boolean,
) {
  if (alpha <= 0) return;
  const { width, height, small } = camera;
  const { rows } = reading.piece;
  const way = reading.grown ? 1 : ease(t / 0.7);
  const from = reading.from ?? wallQuad(camera, reading.piece, reading.building);
  const whole = { left: 0, leftTop: 0, leftBottom: height, right: width, rightTop: 0, rightBottom: height };
  const quad = blendQuad(from, whole, way);
  const y = Math.min(quad.leftTop, quad.rightTop);
  const bottom = Math.max(quad.leftBottom, quad.rightBottom);
  const area = { x: quad.left, y, width: quad.right - quad.left, height: bottom - y };

  const rowHeight = small ? 15.2 : 19;
  const margin = small ? 12 : 16;
  const space = height - margin * 2;
  /** The part of the code that does not fit. Short code stands in the middle. */
  const overflow = Math.max(0, rows.length * rowHeight - space);
  const above = overflow > 0 ? margin : margin + (space - rows.length * rowHeight) / 2;
  const light = (t - LIGHT_START) / LIGHT_SECONDS;
  // The code slides in. If it is longer than the block, it goes on with the light.
  const slide = (1 - ease((t - 0.25) / 0.8)) * rowHeight * (reading.grown ? 3 : 7) - overflow * ease(light);
  const code = { rows, small, rowHeight, top: y + above, slide, light };

  g.save();
  if (!reading.grown) drawGlow(g, quad, (1 - way) * alpha);
  drawPaper(g, area, reading, way, t, alpha);
  drawRows(g, fonts, area, code, t, alpha);
  if (!still) drawBeam(g, area, code, t, alpha);
  g.restore();
}
