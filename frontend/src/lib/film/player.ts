import type { FilmData, RepoStatus } from "../types";
import { Camera } from "./camera";
import { connectScene } from "./connectScene";
import { copyScene } from "./copyScene";
import { readFilmData, type FilmRepo } from "./data";
import { COLORS, FAINT, GREY, blankMarks, clamp, copyMarks, ease, mix } from "./draw";
import type { Globe } from "./globe";
import { drawGround, drawLight, pose } from "./ground";
import { SWING_START, learnScene } from "./learnScene";
import { readScene } from "./readScene";
import { UNITS, type Film, type Learned, type Scene } from "./scene";
import { CONNECT, GROUND, LEARN, SCENE_SECONDS, canPlay, filmParts, latestScene, nextScene } from "./schedule";
import { splitScene } from "./splitScene";

/** The names of a scene fade out in this time before the next one starts. */
const LEAVE_SECONDS = 0.45;
/** Without motion each scene shows its picture at this time. In the last one a ring passes until 5.3. */
const END_PICTURE = [5, 5, 5, 5, 5.35];

/** What the page knows about the repo. */
export interface FilmInput {
  data: FilmData | null;
  status: RepoStatus;
  openedLate: boolean;
  learned: Learned | null;
  /** The backend is copying the repo, and there is no data for the film yet. */
  copying: boolean;
}

/** What the page has to know about the film. */
export interface FilmView {
  scene: number;
  /** The scene has had its time: the film goes on as soon as the next one has its data. */
  over: boolean;
  /** The next scene has no data, or there is none. */
  last: boolean;
  /** The reader chose the scene. */
  replay: boolean;
}

/** Plays the film of a repo on a canvas. It draws only while the tab is visible. */
export class FilmPlayer implements Film {
  readonly ctx: CanvasRenderingContext2D;
  readonly font: string;
  readonly still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  readonly camera = new Camera();
  readonly globe: Globe = { yaw: 0, tilt: 0, left: 0, last: 0, dt: 0 };
  clock = 0;
  leaving = 1;
  lit = 0;
  waited = false;

  private input: FilmInput = { data: null, status: "pending", openedLate: false, learned: null, copying: false };
  /** The data of the repo that is on the screen. */
  private data: FilmData | null = null;
  private parts = filmParts(null);
  private repo: FilmRepo | null = null;
  private scenes: Scene[] = [];
  private scene = GROUND;
  /** False after a jump: the scene then stays. */
  private playing = true;
  /** Clock time when the scene started, and the seconds it has waited for data. */
  private start = 0;
  private held = 0;

  /** Where every line is now, and where it was when the scene started. */
  private now = blankMarks(0);
  private from = blankMarks(0);
  /** The lines of each colour, collected for every frame. */
  private buckets: Int32Array[] = [];
  private readonly used = new Int32Array(COLORS.length);

  private frameId = 0;
  private lastFrame = 0;
  private caption = "";
  private view: FilmView = { scene: GROUND, over: false, last: false, replay: false };
  private readonly sizeWatch = new ResizeObserver(() => this.resize());

  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly counter: HTMLElement,
    /** Takes the number of a scene and how far it is, 0 to 1, with every frame. */
    private readonly onStep: (scene: number, count: string, fill: number) => void,
    private readonly onView: (view: FilmView) => void,
    private readonly onCaption: (caption: string) => void,
  ) {
    this.ctx = canvas.getContext("2d")!;
    this.font = getComputedStyle(canvas).fontFamily;
    this.sizeWatch.observe(canvas);
    document.addEventListener("visibilitychange", this.handleVisibility);
  }

  get ready() {
    return this.input.status === "ready";
  }

  get learned() {
    return this.input.learned;
  }

  /** Takes over what the page knows. The next frame shows it. */
  update(input: FilmInput) {
    this.input = input;
    this.wake();
  }

  /** Plays one scene and stays there. */
  jump(scene: number) {
    if (!this.repo) return;
    this.playing = false;
    this.enter(scene, true);
    this.wake();
  }

  /** The viewer turns the picture by this many pixels. */
  turn(dx: number, dy: number) {
    this.camera.turnX += dx * 0.006;
    this.camera.turnY = Math.max(-1, Math.min(1, this.camera.turnY + dy * 0.005));
    this.wake();
  }

  stop() {
    cancelAnimationFrame(this.frameId);
    this.sizeWatch.disconnect();
    document.removeEventListener("visibilitychange", this.handleVisibility);
  }

  say = (caption: string) => {
    if (caption === this.caption) return;
    this.caption = caption;
    this.onCaption(caption);
  };

  private handleVisibility = () => {
    cancelAnimationFrame(this.frameId);
    this.frameId = 0;
    this.wake();
  };

  /** Asks for the next frame, if none is coming. */
  private wake() {
    if (this.frameId || document.hidden) return;
    this.frameId = requestAnimationFrame(this.frame);
  }

  private frame = (ms: number) => {
    this.frameId = 0;
    const seconds = Math.min(0.05, (ms - this.lastFrame) / 1000);
    this.lastFrame = ms;
    // The size is not known yet: resize() asks again.
    if (!this.camera.width) return;
    this.advance(seconds);
    this.draw();
    if (!this.still) this.wake();
  };

  private advance(seconds: number) {
    if (!this.still) this.clock += seconds;
    const isNew = this.input.data !== this.data;
    if (isNew) this.readData();
    if (!this.playing) return;

    if (this.still) {
      const latest = this.input.status === "pending" ? GROUND : latestScene(this.parts);
      if (isNew || latest !== this.scene) this.enter(latest, true);
      return;
    }

    // Asked a little early, so that the names can fade out before the change.
    const next = nextScene({
      scene: this.scene,
      seconds: this.clock - this.start - this.held + LEAVE_SECONDS,
      parts: this.parts,
      status: this.input.status,
      openedLate: this.input.openedLate,
    });
    if (next === this.scene) {
      this.leaving = 1;
      return;
    }
    if (next === GROUND || this.scene === GROUND) {
      this.enter(next, true);
      return;
    }
    this.leaving -= seconds / LEAVE_SECONDS;
    if (this.leaving <= 0) this.enter(next, false);
  }

  /** Takes new data. A scene that is on goes on with it. */
  private readData() {
    this.data = this.input.data;
    this.parts = filmParts(this.data);
    this.repo = this.data && readFilmData(this.data);
    const count = this.repo?.lines.length ?? 0;
    this.now = blankMarks(count);
    this.from = blankMarks(count);
    this.buckets = COLORS.map(() => new Int32Array(count));
    if (this.repo) {
      this.buildScenes();
    } else {
      this.playing = true;
      this.enter(GROUND, true);
    }
  }

  /** Makes the scenes for the data and the size. The running one keeps its time, its turn and its light. */
  private buildScenes() {
    if (!this.repo) return;
    this.scenes = [
      copyScene(this, this.repo),
      readScene(this, this.repo),
      splitScene(this, this.repo),
      learnScene(this, this.repo),
      connectScene(this, this.repo),
    ];
    if (this.scene === GROUND) return;
    const { lit, waited } = this;
    const globe = { ...this.globe };
    this.comeFromBefore(this.scene);
    Object.assign(this.globe, globe);
    this.lit = lit;
    this.waited = waited;
  }

  /** Puts every line where the scene before this one leaves it. */
  private comeFromBefore(scene: number) {
    const before = this.scenes[Math.max(0, scene - 1)];
    const seconds = scene === 0 ? 0 : SCENE_SECONDS[scene - 1];
    before.enter?.();
    before.move(seconds, seconds);
    copyMarks(this.now, before.goal);
    if (scene === 0) this.now.w.fill(0);
    copyMarks(this.from, this.now);
  }

  private resize() {
    const { clientWidth, clientHeight } = this.canvas;
    if (!clientWidth || !clientHeight) return;
    const sharp = Math.min(2, window.devicePixelRatio || 1);
    this.camera.width = clientWidth;
    this.camera.height = clientHeight;
    this.canvas.width = clientWidth * sharp;
    this.canvas.height = clientHeight * sharp;
    this.ctx.setTransform(sharp, 0, 0, sharp, 0, 0);
    this.buildScenes();
    // A new size clears the canvas, so the frame is drawn before it is shown.
    this.draw();
    this.wake();
  }

  /** Starts a scene, from where the lines are now or, after a jump, from the end of the scene before. */
  private enter(scene: number, jumped: boolean) {
    if (jumped && scene !== GROUND) this.comeFromBefore(scene);
    else copyMarks(this.from, this.now);
    this.scene = scene;
    this.start = this.clock - (this.still ? END_PICTURE[scene] ?? 0 : 0);
    this.held = 0;
    this.leaving = 1;
    this.globe.last = this.clock;
    this.scenes[scene]?.enter?.();
    this.say(UNITS[scene] ?? "");
  }

  private draw() {
    const { ctx, camera } = this;
    ctx.globalAlpha = 1;
    ctx.clearRect(0, 0, camera.width, camera.height);
    const age = this.clock - this.start;
    if (this.scene === GROUND) {
      pose(this, 0, 0, 1);
      const { status, copying } = this.input;
      let caption = "";
      if (status === "pending") caption = "Waiting for its turn";
      else if (copying) caption = "Copying from GitHub";
      // While the repo is waited for, the grid is all there is to see, so it is brighter.
      drawGround(this, null, (this.still ? 1 : clamp(age / 1.2)) * (caption ? 2.5 : 1), 0);
      if (copying && !this.still) drawLight(this);
      this.say(caption);
      this.writeCounter(null, 0);
      this.tellPage(false, 0);
      return;
    }

    const scene = this.scenes[this.scene];
    if (this.scene === LEARN && !this.parts.directions) this.held = Math.max(this.held, age - SWING_START);
    const t = age - this.held;
    scene.move(t, age);
    scene.under(t, age);
    this.drawLines(scene, age);
    ctx.globalAlpha = 1;
    scene.over(t, age);
    const share = scene.progress(t);
    this.writeCounter(scene, share);
    this.tellPage(share === 1, t);
  }

  /** Moves every line towards its goal and draws them, one colour after another. */
  private drawLines(scene: Scene, age: number) {
    const { ctx, now, from, used, buckets } = this;
    const goal = scene.goal;
    const lines = this.repo?.lines ?? [];
    used.fill(0);
    for (let i = 0; i < lines.length; i++) {
      const way = scene.blend === null ? 1 : ease(age / scene.blend - scene.delay(lines[i]));
      now.x[i] = mix(from.x[i], goal.x[i], way);
      now.y[i] = mix(from.y[i], goal.y[i], way);
      now.w[i] = mix(from.w[i], goal.w[i], way);
      now.h[i] = mix(from.h[i], goal.h[i], way);
      now.rise[i] = mix(from.rise[i], goal.rise[i], way);
      const color = way > 0.5 ? goal.color[i] : from.color[i];
      now.color[i] = color;
      buckets[color][used[color]] = i;
      used[color]++;
    }

    // Changing the colour is slow, so all lines of one colour are drawn together.
    ctx.lineWidth = 1;
    for (let color = 0; color < COLORS.length; color++) {
      if (!used[color]) continue;
      const list = buckets[color];
      ctx.globalAlpha = (color % FAINT === GREY ? 0.6 : 0.92) * (color >= FAINT ? 0.34 : 1) * scene.fade;
      if (scene.strokes) {
        ctx.strokeStyle = COLORS[color];
        ctx.beginPath();
        for (let j = 0; j < used[color]; j++) {
          const i = list[j];
          const w = now.w[i];
          const rise = now.rise[i];
          if (w * w + rise * rise <= 0.05) continue;
          ctx.moveTo(now.x[i], now.y[i]);
          ctx.lineTo(now.x[i] + w, now.y[i] + rise);
        }
        ctx.stroke();
      } else {
        ctx.fillStyle = COLORS[color];
        for (let j = 0; j < used[color]; j++) {
          const i = list[j];
          if (now.w[i] > 0.1) ctx.fillRect(now.x[i], now.y[i], now.w[i], now.h[i]);
        }
      }
    }
  }

  /** Writes the counter and tells the steps beside the film how far the scene is. share is from 0 to 1. */
  private writeCounter(scene: Scene | null, share: number) {
    let fill = share;
    let count = "";
    if (scene) {
      count = Math.round(scene.total * share).toLocaleString("en");
      // After the wait the pieces have been counted already.
      if (this.scene === LEARN && this.waited) {
        count = scene.total.toLocaleString("en");
        fill = 1;
      }
      if (this.scene === LEARN && !this.parts.directions && !this.ready) {
        // The backend counts smaller parts of the code, so its share is taken of the pieces.
        const learned = this.learned?.total ? this.learned.done / this.learned.total : 0;
        count = `${Math.round(scene.total * learned).toLocaleString("en")} of ${count}`;
        fill = learned;
      }
    }
    if (this.counter.textContent !== count) this.counter.textContent = count;
    // Without motion the line of a step is empty or full.
    if (scene) this.onStep(this.scene, count, this.still ? Math.floor(fill) : fill);
  }

  /** Tells the page when the scene or its state has changed. done: the counter has reached its end. */
  private tellPage(done: boolean, t: number) {
    const last = this.scene === CONNECT || !canPlay(this.scene + 1, this.parts);
    // The last scene stays for good, so its counter ends it.
    const timeUp = this.still || this.scene === CONNECT || t + LEAVE_SECONDS >= SCENE_SECONDS[this.scene];
    const over = done && timeUp;
    const replay = !this.playing;
    const { view } = this;
    if (this.scene === view.scene && over === view.over && last === view.last && replay === view.replay) return;
    this.view = { scene: this.scene, over, last, replay };
    this.onView(this.view);
  }
}
