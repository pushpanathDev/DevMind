import { clamp, mix } from "../film/draw";
import type { Camera, Point } from "./camera";
import type { Building } from "./city";

/** The light starts and ends this far from the middle, beside the city. */
export const EDGE = 1.55;

/** The glow, the grid and the plots. A plot stays when its building has gone. */
export function drawGround(g: CanvasRenderingContext2D, camera: Camera, city: Iterable<Building>) {
  const { width, height, pose } = camera;
  g.globalAlpha = 1;
  const x = width * (0.5 + pose.right);
  const y = height * (0.62 + pose.down);
  const glow = g.createRadialGradient(x, y, 0, x, y, width * 0.55);
  glow.addColorStop(0, "rgba(60,105,190,.2)");
  glow.addColorStop(1, "rgba(60,105,190,0)");
  g.fillStyle = glow;
  g.fillRect(0, 0, width, height);

  g.strokeStyle = "#548cff";
  g.lineWidth = 1;
  g.globalAlpha = 0.13;
  g.beginPath();
  for (let i = -10; i <= 10; i++) camera.trace(g, [[i * 0.15, 0, -0.95], [i * 0.15, 0, 0.95]]);
  for (let i = -6; i <= 6; i++) camera.trace(g, [[-1.5, 0, i * 0.158], [1.5, 0, i * 0.158]]);
  g.stroke();

  g.globalAlpha = 0.2;
  g.strokeStyle = "#8cc8ff";
  g.beginPath();
  for (const { x0, x1, z0, z1 } of city) {
    camera.trace(g, [[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1], [x0, 0, z0]]);
  }
  g.stroke();
}

/** The wall of light that reads the city, at this place between the two edges. */
export function drawLight(g: CanvasRenderingContext2D, camera: Camera, x: number, alpha: number) {
  if (Math.abs(x) > 1.5 || alpha <= 0) return;
  const corners: Point[] = [[x, 0, -0.9], [x, 0, 0.9], [x, 0.62, 0.9], [x, 0.62, -0.9]];
  camera.project(...corners[0]);
  const bottom = camera.y;
  camera.project(...corners[3]);
  const wall = g.createLinearGradient(0, camera.y, 0, bottom);
  wall.addColorStop(0, "rgba(140,200,255,0)");
  wall.addColorStop(1, "rgba(140,200,255,.34)");
  g.globalAlpha = alpha;
  g.fillStyle = wall;
  g.beginPath();
  camera.trace(g, corners);
  g.fill();

  g.beginPath();
  camera.trace(g, [corners[0], corners[1]]);
  g.strokeStyle = "rgba(140,200,255,.25)";
  g.lineWidth = 9;
  g.stroke();
  g.strokeStyle = "#eaf5ff";
  g.lineWidth = 2;
  g.stroke();
}

/** Light that runs along the ground from one building to another. way is how far it has come, 0 to 1. */
export function drawStreet(
  g: CanvasRenderingContext2D, camera: Camera, from: Building, to: Building, way: number, alpha: number,
) {
  if (way <= 0 || alpha <= 0) return;
  const startX = (from.x0 + from.x1) / 2;
  const startZ = from.z0 - 0.035;
  const endX = (to.x0 + to.x1) / 2;
  const endZ = to.z0 - 0.035;
  // Along the front of the first building, and then to the front of the other one.
  const across = Math.abs(endX - startX);
  const done = way * (across + Math.abs(endZ - startZ));
  const points: Point[] = [[startX, 0, startZ], [mix(startX, endX, clamp(done / (across || 1))), 0, startZ]];
  if (done > across) points.push([endX, 0, mix(startZ, endZ, (done - across) / (Math.abs(endZ - startZ) || 1))]);

  g.globalCompositeOperation = "lighter";
  g.strokeStyle = "#8cc8ff";
  g.lineCap = "round";
  g.lineJoin = "round";
  g.beginPath();
  camera.trace(g, points);
  g.globalAlpha = 0.16 * alpha;
  g.lineWidth = 9;
  g.stroke();
  g.globalAlpha = 0.95 * alpha;
  g.lineWidth = 2.2;
  g.stroke();
  g.lineCap = "butt";
  g.lineJoin = "miter";

  // trace() leaves the camera at the head of the light.
  const { x, y } = camera;
  const head = g.createRadialGradient(x, y, 0, x, y, 16);
  head.addColorStop(0, "#fff");
  head.addColorStop(1, "rgba(140,200,255,0)");
  g.globalAlpha = (way < 1 ? 1 : 0.55) * alpha;
  g.fillStyle = head;
  g.fillRect(x - 16, y - 16, 32, 32);
  g.globalCompositeOperation = "source-over";
}
