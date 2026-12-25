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
  private cosTilt = 1;
  private sinTilt = 0;

  /** The free part of the canvas, above the caption. */
  box() {
    if (this.width < 560) return { x: 14, y: 20, width: this.width - 28, height: this.height - 120 };
    return { x: 34, y: 30, width: this.width - 68, height: this.height - 122 };
  }

  view(yaw: number, tilt: number, size: number, down = 0, left = 0) {
    const turned = yaw + this.turnX;
    const tilted = Math.max(-1.2, Math.min(1.571, tilt + this.turnY));
    this.cosYaw = Math.cos(turned);
    this.sinYaw = Math.sin(turned);
    this.cosTilt = Math.cos(tilted);
    this.sinTilt = Math.sin(tilted);
    const { x, y, width, height } = this.box();
    this.scale = Math.max(20, size);
    this.midX = x + width / 2 - left;
    this.midY = y + height / 2 + down;
  }

  project(x: number, y: number, z: number) {
    const across = x * this.cosYaw - z * this.sinYaw;
    const away = x * this.sinYaw + z * this.cosYaw;
    this.depth = -y * this.sinTilt + away * this.cosTilt;
    this.size = 3.6 / (3.6 + this.depth);
    this.x = this.midX + across * this.scale * this.size;
    this.y = this.midY - (y * this.cosTilt + away * this.sinTilt) * this.scale * this.size;
  }

  /** Adds a closed shape to the current path. */
  trace(ctx: CanvasRenderingContext2D, points: [number, number, number][]) {
    for (let i = 0; i < points.length; i++) {
      this.project(...points[i]);
      if (i === 0) ctx.moveTo(this.x, this.y);
      else ctx.lineTo(this.x, this.y);
    }
    ctx.closePath();
  }
}
