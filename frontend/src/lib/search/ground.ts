import { clamp, mix } from "../film/draw";
import type { Camera, Point } from "./camera";
import type { Building } from "./city";

/** The light starts and ends this far from the middle, beside the city. */
export const EDGE = 1.55;

/** The glow, the grid and the plots. A plot stays when its building has gone. */
export function drawGround(ctx: CanvasRenderingContext2D, camera: Camera, city: Iterable<Building>) {
  const { width, height, pose } = camera;
  ctx.globalAlpha = 1;
  const x = width * (0.5 + pose.right);
  const y = height * (0.62 + pose.down);
  const glow = ctx.createRadialGradient(x, y, 0, x, y, width * 0.55);
  glow.addColorStop(0, "rgba(60,105,190,.2)");
  glow.addColorStop(1, "rgba(60,105,190,0)");
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  ctx.strokeStyle = "#548cff";
  ctx.lineWidth = 1;
  ctx.globalAlpha = 0.13;
  ctx.beginPath();
  for (let i = -10; i <= 10; i++) camera.trace(ctx, [[i * 0.15, 0, -0.95], [i * 0.15, 0, 0.95]]);
  for (let i = -6; i <= 6; i++) camera.trace(ctx, [[-1.5, 0, i * 0.158], [1.5, 0, i * 0.158]]);
  ctx.stroke();

  ctx.globalAlpha = 0.2;
  ctx.strokeStyle = "#8cc8ff";
  ctx.beginPath();
  for (const { x0, x1, z0, z1 } of city) {
    camera.trace(ctx, [[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1], [x0, 0, z0]]);
  }
  ctx.stroke();
}

/** The wall of light that reads the city, at this place between the two edges. */
export function drawLight(ctx: CanvasRenderingContext2D, camera: Camera, x: number, alpha: number) {
  if (Math.abs(x) > 1.5 || alpha <= 0) return;
  const corners: Point[] = [[x, 0, -0.9], [x, 0, 0.9], [x, 0.62, 0.9], [x, 0.62, -0.9]];
  camera.project(...corners[0]);
  const bottom = camera.y;
  camera.project(...corners[3]);
  const wall = ctx.createLinearGradient(0, camera.y, 0, bottom);
  wall.addColorStop(0, "rgba(140,200,255,0)");
  wall.addColorStop(1, "rgba(140,200,255,.34)");
  ctx.globalAlpha = alpha;
  ctx.fillStyle = wall;
  ctx.beginPath();
  camera.trace(ctx, corners);
  ctx.fill();

  ctx.beginPath();
  camera.trace(ctx, [corners[0], corners[1]]);
  ctx.strokeStyle = "rgba(140,200,255,.25)";
  ctx.lineWidth = 9;
  ctx.stroke();
  ctx.strokeStyle = "#eaf5ff";
  ctx.lineWidth = 2;
  ctx.stroke();
}

/** Light that runs along the ground from one building to another. way is how far it has come, 0 to 1. */
export function drawStreet(
  ctx: CanvasRenderingContext2D, camera: Camera, from: Building, to: Building, way: number, alpha: number,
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

  ctx.globalCompositeOperation = "lighter";
  ctx.strokeStyle = "#8cc8ff";
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.beginPath();
  camera.trace(ctx, points);
  ctx.globalAlpha = 0.16 * alpha;
  ctx.lineWidth = 9;
  ctx.stroke();
  ctx.globalAlpha = 0.95 * alpha;
  ctx.lineWidth = 2.2;
  ctx.stroke();
  ctx.lineCap = "butt";
  ctx.lineJoin = "miter";

  // trace() leaves the camera at the head of the light.
  const { x, y } = camera;
  const head = ctx.createRadialGradient(x, y, 0, x, y, 16);
  head.addColorStop(0, "#fff");
  head.addColorStop(1, "rgba(140,200,255,0)");
  ctx.globalAlpha = (way < 1 ? 1 : 0.55) * alpha;
  ctx.fillStyle = head;
  ctx.fillRect(x - 16, y - 16, 32, 32);
  ctx.globalCompositeOperation = "source-over";
}
