import { mix } from "../film/draw";

/** Below this width the cards stand under the buildings instead of beside them. */
const SMALL_WIDTH = 560;

/** A view of the city. right and down move the picture, as a share of the canvas, to make room for the cards. */
export interface Pose {
  /** The point the camera looks at: x to the right, y up, z away from the viewer. */
  x: number;
  y: number;
  z: number;
  zoom: number;
  yaw: number;
  tilt: number;
  right: number;
  down: number;
}

/** A box on the ground with a height. */
export interface Box {
  x0: number;
  x1: number;
  z0: number;
  z1: number;
  height: number;
}

/** How fit() shows its boxes: the angles, and their size and middle on the canvas, as shares of it. */
interface FitView {
  yaw: number;
  tilt: number;
  width: number;
  height: number;
  midX: number;
  midY: number;
}

export type Point = [number, number, number];

export const WIDE: Pose = { x: 0, y: 0.1, z: 0.02, zoom: 1, yaw: -0.5, tilt: 0.52, right: 0, down: 0.06 };
/** The whole city, moved aside for cards that have no building. */
export const ASIDE: Pose = { ...WIDE, zoom: 0.85, right: -0.2, down: 0.1 };

export class Camera {
  /** Size of the canvas in CSS pixels. */
  width = 0;
  height = 0;
  /** The result of project(): place on the screen and distance. */
  x = 0;
  y = 0;
  depth = 0;

  pose = WIDE;
  private scale = 1;
  private cosYaw = 1;
  private sinYaw = 0;
  private cosTilt = 1;
  private sinTilt = 0;

  get small() {
    return this.width < SMALL_WIDTH;
  }

  look(pose: Pose) {
    this.pose = pose;
    this.cosYaw = Math.cos(pose.yaw);
    this.sinYaw = Math.sin(pose.yaw);
    this.cosTilt = Math.cos(pose.tilt);
    this.sinTilt = Math.sin(pose.tilt);
    this.scale = Math.min(this.width / 2.75, this.height / 1.45) * pose.zoom;
  }

  project(x: number, y: number, z: number) {
    const { pose } = this;
    const across = (x - pose.x) * this.cosYaw - (z - pose.z) * this.sinYaw;
    const away = (x - pose.x) * this.sinYaw + (z - pose.z) * this.cosYaw;
    const up = y - pose.y;
    this.depth = -up * this.sinTilt + away * this.cosTilt;
    const size = 3.4 / Math.max(0.5, 3.4 + this.depth);
    this.x = this.width * (0.5 + pose.right) + across * this.scale * size;
    this.y = this.height * (0.5 + pose.down) - (up * this.cosTilt + away * this.sinTilt) * this.scale * size;
  }

  /** Adds a line through these points to the current path. */
  trace(ctx: CanvasRenderingContext2D, points: Point[]) {
    for (let i = 0; i < points.length; i++) {
      this.project(...points[i]);
      if (i === 0) ctx.moveTo(this.x, this.y);
      else ctx.lineTo(this.x, this.y);
    }
  }

  /** The pose that shows these boxes inside a part of the canvas. */
  fit(boxes: Box[], { yaw, tilt, width, height, midX, midY }: FitView): Pose {
    const ground = around(boxes);
    const pose: Pose = {
      x: (ground.x0 + ground.x1) / 2, y: 0.15, z: (ground.z0 + ground.z1) / 2, zoom: 1, yaw, tilt, right: 0, down: 0,
    };
    const before = this.pose;
    let [left, right, top, bottom] = this.edges(boxes, pose);
    pose.zoom = Math.min(2.4, (this.width * width) / (right - left), (this.height * height) / (bottom - top));
    [left, right, top, bottom] = this.edges(boxes, pose);
    pose.right = (this.width * midX - (left + right) / 2) / this.width;
    pose.down = (this.height * midY - (top + bottom) / 2) / this.height;
    this.look(before);
    return pose;
  }

  /** Left, right, top and bottom of the boxes on the screen. */
  private edges(boxes: Box[], pose: Pose): [number, number, number, number] {
    this.look(pose);
    let left = Infinity;
    let right = -Infinity;
    let top = Infinity;
    let bottom = -Infinity;
    for (const box of boxes) {
      for (const x of [box.x0, box.x1]) {
        for (const z of [box.z0, box.z1]) {
          for (const y of [0, box.height]) {
            this.project(x, y, z);
            left = Math.min(left, this.x);
            right = Math.max(right, this.x);
            top = Math.min(top, this.y);
            bottom = Math.max(bottom, this.y);
          }
        }
      }
    }
    return [left, right, top, bottom];
  }
}

/** The ground that holds all the boxes. */
function around(boxes: Box[]): Box {
  const all: Box = { ...boxes[0] };
  for (const box of boxes) {
    all.x0 = Math.min(all.x0, box.x0);
    all.x1 = Math.max(all.x1, box.x1);
    all.z0 = Math.min(all.z0, box.z0);
    all.z1 = Math.max(all.z1, box.z1);
  }
  return all;
}

/** A pose on the way from a to b. */
export function blend(a: Pose, b: Pose, way: number): Pose {
  return {
    x: mix(a.x, b.x, way),
    y: mix(a.y, b.y, way),
    z: mix(a.z, b.z, way),
    // Even steps for the eye: from 1 to 2 like from 2 to 4.
    zoom: Math.exp(mix(Math.log(a.zoom), Math.log(b.zoom), way)),
    yaw: mix(a.yaw, b.yaw, way),
    tilt: mix(a.tilt, b.tilt, way),
    right: mix(a.right, b.right, way),
    down: mix(a.down, b.down, way),
  };
}
