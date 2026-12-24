/** The view of the film. In its space x goes right, y up and z away from the viewer. */
export class Camera {
  /** Size of the canvas in CSS pixels. */
  width = 0;
  height = 0;
  /** Middle of the picture on the screen, and pixels for one unit. */
  midX = 0;
  midY = 0;
  scale = 1;
  /** How far the viewer has turned the picture. */
  turnX = 0;
  turnY = 0;
  /** The result of project(): place on the screen, size and distance. */
  x = 0;
  y = 0;
  size = 1;
  depth = 0;

  private cosYaw = 1;
  private sinYaw = 0;
  private cosPitch = 1;
  private sinPitch = 0;

  /** The free part of the canvas, above the caption: x, y, width, height. */
  box(): [number, number, number, number] {
    if (this.width < 560) return [14, 20, this.width - 28, this.height - 120];
    return [34, 30, this.width - 68, this.height - 122];
  }

  view(yaw: number, pitch: number, size: number, down = 0, left = 0) {
    const turn = yaw + this.turnX;
    const tilt = Math.max(-1.2, Math.min(1.571, pitch + this.turnY));
    this.cosYaw = Math.cos(turn);
    this.sinYaw = Math.sin(turn);
    this.cosPitch = Math.cos(tilt);
    this.sinPitch = Math.sin(tilt);
    const [x, y, w, h] = this.box();
    this.scale = Math.max(20, size);
    this.midX = x + w / 2 - left;
    this.midY = y + h / 2 + down;
  }

  project(x: number, y: number, z: number) {
    const across = x * this.cosYaw - z * this.sinYaw;
    const away = x * this.sinYaw + z * this.cosYaw;
    this.depth = -y * this.sinPitch + away * this.cosPitch;
    this.size = 3.6 / (3.6 + this.depth);
    this.x = this.midX + across * this.scale * this.size;
    this.y = this.midY - (y * this.cosPitch + away * this.sinPitch) * this.scale * this.size;
  }

  /** Adds a closed shape to the current path. */
  trace(g: CanvasRenderingContext2D, points: [number, number, number][]) {
    for (let i = 0; i < points.length; i++) {
      this.project(...points[i]);
      if (i === 0) g.moveTo(this.x, this.y);
      else g.lineTo(this.x, this.y);
    }
    g.closePath();
  }
}
