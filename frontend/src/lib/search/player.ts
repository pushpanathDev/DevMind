import { clamp, ease, mix, random } from "../film/draw";
import { BUSY_MS, SCENE_MS, type PictureKind } from "../searchScenes";
import type { AgentStep, CityFile, ContextChunk } from "../types";
import { drawBuilding, drawCounts, drawMatches, type Hit } from "./buildings";
import { ASIDE, Camera, WIDE, blend, type Pose } from "./camera";
import { MAX_CARDS, drawCard, moveCard, slotQuad, type Card, type Fonts, type Quad } from "./cards";
import { planCity, type Building } from "./city";
import { EDGE, drawGround, drawLight, drawStreet } from "./ground";
import { readPicture, type Picture, type Piece } from "./pictures";
import { drawReading, type Reading } from "./reading";

/** The colour of the block, over the city while code covers it. */
const BLOCK = "#0e1015";
/** Seconds of the light for the whole city: while nothing is found yet, for a result, and for a step without one. */
const WAIT_PASS = 2.2;
const FOUND_PASS = 1.15;
const EMPTY_PASS = 1.6;
/** The rest between two passes. */
const PAUSE = 0.35;
/** Without motion every picture is shown as it is long after its start. */
const END = 60;

/** What the page knows about the search. */
export interface SearchInput {
  picture: PictureKind;
  step: AgentStep | null;
  contexts: ContextChunk[];
  city: CityFile[] | null;
  busy: boolean;
}

/** One pass of the light: where it starts, when, and how long it takes. */
interface Light {
  from: number;
  start: number;
  seconds: number;
  /** It passes again and again. */
  again: boolean;
  /** When it was sent away by another picture. */
  goneAt: number | null;
}

interface Street {
  from: Building;
  to: Building;
  start: number;
}

/** Slow end, and a little too big just before it. */
function swell(t: number): number {
  const k = clamp(t) - 1;
  return 1 + 2.25 * k * k * k + 1.25 * k * k;
}

/** Plays the search on a canvas. Each picture goes on from what is on the screen. It draws only while the tab is visible. */
export class SearchPlayer {
  private readonly g: CanvasRenderingContext2D;
  private readonly fonts: Fonts;
  private readonly still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  private readonly camera = new Camera();

  private input: SearchInput | null = null;
  private picture: Picture = { kind: "wait", matches: [], pieces: [], callers: false };
  /** Seconds since the start, and the same for the pictures, which play faster when steps wait. */
  private clock = 0;
  private time = 0;
  /** When the picture started. */
  private start = 0;

  private city = new Map<string, Building>();
  /** The buildings that this picture needs. The others sink. */
  private needed = new Set<Building>();
  private light: Light = { from: -EDGE, start: PAUSE, seconds: WAIT_PASS, again: true, goneAt: null };
  private hits: Hit[] = [];
  private streets: Street[] = [];
  private cards: Card[] = [];
  private reading: Reading | null = null;
  private readingStart = 0;
  /** What the picture before has left. It fades. */
  private oldHits: Hit[] = [];
  private oldStreets: Street[] = [];
  private oldReading: Reading | null = null;
  private oldReadingStart = 0;

  private poseFrom: Pose = WIDE;
  private poseGoal: Pose = WIDE;

  private frameId = 0;
  private lastFrame = 0;
  private stopped = false;
  private readonly sizeWatch = new ResizeObserver(() => this.resize());

  constructor(private readonly canvas: HTMLCanvasElement) {
    this.g = canvas.getContext("2d")!;
    const mono = getComputedStyle(document.documentElement).getPropertyValue("--font-mono").trim();
    this.fonts = { sans: getComputedStyle(canvas).fontFamily, mono: mono ? `${mono}, monospace` : "monospace" };
    this.sizeWatch.observe(canvas);
    document.addEventListener("visibilitychange", this.handleVisibility);
    // A card is drawn only once, so it is drawn again when the font for its code has arrived.
    void document.fonts.load(`12px ${this.fonts.mono}`).then(this.redrawCards, () => {});
  }

  /** Takes over what the page knows. The next picture shows it. */
  update(input: SearchInput) {
    const before = this.input;
    this.input = input;
    if (input.city && input.city !== before?.city) this.readCity(input.city, before === null);
    if (input.picture !== (before?.picture ?? "wait") || input.step !== (before?.step ?? null)) {
      if (input.picture === "nothing") this.passOnce();
      else if (input.picture !== "wait") this.enter(readPicture(input.picture, input.step, input.contexts));
    }
    this.wake();
  }

  stop() {
    this.stopped = true;
    cancelAnimationFrame(this.frameId);
    this.sizeWatch.disconnect();
    document.removeEventListener("visibilitychange", this.handleVisibility);
  }

  private redrawCards = () => {
    if (this.stopped) return;
    for (const card of this.cards) {
      card.bars = null;
      card.sheet = null;
    }
    this.wake();
  };

  private handleVisibility = () => {
    cancelAnimationFrame(this.frameId);
    this.frameId = 0;
    this.wake();
  };

  /** Asks for the next picture, if none is coming. */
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
    this.clock += seconds;
    this.time += seconds * (this.input?.busy ? SCENE_MS / BUSY_MS : 1);
    this.draw();
    if (!this.still) this.wake();
  };

  private resize() {
    const { clientWidth, clientHeight } = this.canvas;
    if (!clientWidth || !clientHeight) return;
    const { camera } = this;
    const sharp = Math.min(2, window.devicePixelRatio || 1);
    const wide = camera.width ? clientWidth / camera.width : 1;
    const high = camera.height ? clientHeight / camera.height : 1;
    camera.width = clientWidth;
    camera.height = clientHeight;
    this.canvas.width = clientWidth * sharp;
    this.canvas.height = clientHeight * sharp;
    this.g.setTransform(sharp, 0, 0, sharp, 0, 0);

    const scale = ([x0, top0, bottom0, x1, top1, bottom1]: Quad): Quad =>
      [x0 * wide, top0 * high, bottom0 * high, x1 * wide, top1 * high, bottom1 * high];
    for (const card of this.cards) card.from = card.from && scale(card.from);
    for (const reading of [this.reading, this.oldReading]) {
      if (reading?.from) reading.from = scale(reading.from);
    }
    this.poseGoal = this.aim();
    // A new size clears the canvas, so the picture is drawn before it is shown.
    this.draw();
    this.wake();
  }

  /** The city can arrive in the middle of a search. Then it rises, and the picture starts again with it. */
  private readCity(files: CityFile[], fromStart: boolean) {
    this.city = planCity(files, fromStart ? 1 : 0);
    this.start = this.time;
    if (this.picture.kind !== "wait") this.enter(this.picture);
  }

  /** Seconds since the picture started. */
  private get age() {
    return this.still ? END : this.time - this.start;
  }

  // ---- the start of a picture

  private enter(picture: Picture) {
    const { camera } = this;
    this.poseFrom = this.pose();
    this.oldHits = this.hits;
    this.oldStreets = this.streets;
    this.oldReading = this.reading;
    this.oldReadingStart = this.readingStart;
    for (const hit of this.oldHits) hit.alphaFrom = hit.alpha;
    for (const building of this.city.values()) {
      building.upFrom = building.up;
      building.brightFrom = building.bright;
    }

    this.picture = picture;
    this.start = this.time;
    this.hits = [];
    this.streets = [];
    this.reading = null;
    this.needed = new Set();
    const scans = picture.kind === "search" || picture.kind === "used";
    if (scans) this.lightForResult();
    else if (this.light.goneAt === null) this.light.goneAt = this.time;

    for (const { file, lines } of picture.matches) {
      const building = this.city.get(file);
      if (!building) continue;
      this.needed.add(building);
      this.hits.push({ building, lines, alpha: 0, alphaFrom: 0, size: 0 });
    }

    if (picture.kind === "read") this.startReading(picture.pieces[0]);
    else this.placeCards(this.cardPieces(picture));
    if (picture.kind === "links") this.planStreets(picture.pieces);
    // Every file of a quick answer stays, also when its piece has no card.
    for (const { file } of picture.kind === "used" ? picture.pieces : []) {
      const building = this.city.get(file);
      if (building) this.needed.add(building);
    }

    for (const building of this.city.values()) {
      const { gap } = building;
      if (!gap) continue;
      gap.from = gap.open;
      // The function is still outside.
      gap.goal = picture.pieces.some((piece) => piece.key === gap.key) ? 1 : 0;
    }
    if (picture.kind === "open") this.openBuilding(picture.pieces[0]);
    if (camera.width) this.poseGoal = this.aim();
  }

  /** The pieces that come out as cards. */
  private cardPieces({ kind, matches, pieces }: Picture): Piece[] {
    if (kind === "open") return pieces.slice(0, 1);
    if (kind !== "search" || matches.length === 0) return pieces.slice(0, MAX_CARDS);
    // Matching lines light up on the buildings. Only files without a building need a card.
    const homeless: Piece[] = [];
    for (const piece of pieces) {
      if (!this.city.has(piece.file) && homeless.length < MAX_CARDS) homeless.push(piece);
    }
    return homeless;
  }

  /** The light goes on from where it is, or passes once more. */
  private lightForResult() {
    const x = this.lightX();
    const passing = this.light.goneAt === null && x > -EDGE && x < 1.2;
    const from = passing ? x : -EDGE;
    this.light = {
      from,
      start: this.time + (passing ? 0 : 0.2),
      seconds: Math.max(0.35, (FOUND_PASS * (EDGE - from)) / (2 * EDGE)),
      again: false,
      goneAt: null,
    };
  }

  /** Nothing was found: the light passes once, everything else stays as it is. */
  private passOnce() {
    const x = this.lightX();
    this.light.again = false;
    if (this.light.goneAt === null && x > -EDGE && x < EDGE) return;
    this.light = { from: -EDGE, start: this.time + 0.1, seconds: EMPTY_PASS, again: false, goneAt: null };
  }

  /** Gives every piece its place in the stack. Cards that are on the screen go there, new ones come out later. */
  private placeCards(pieces: Piece[]) {
    const before = this.cards;
    this.cards = [];
    const { kind } = this.picture;
    for (let slot = 0; slot < pieces.length; slot++) {
      const piece = pieces[slot];
      const building = this.city.get(piece.file) ?? null;
      if (building) this.needed.add(building);
      const card = before.find((other) => other.piece.key === piece.key && !other.leaving && other.alpha > 0.02);
      let start = 0.75 + slot * 0.13;
      if (kind === "open") start = 0.65;
      if (kind === "links") start = slot === 0 ? 0.1 : 0.05 + slot * 0.28;
      const seconds = kind === "open" ? 1 : 0.8;
      if (card) {
        before.splice(before.indexOf(card), 1);
        // A caller shows other lines than the function itself.
        const sheet = card.piece.call === piece.call ? card.sheet : null;
        this.cards.push({ ...this.leave(card), piece, building, slot, count: pieces.length, leaving: false, start: 0, seconds: 0.6, sheet });
      } else {
        this.cards.push({
          piece, building, slot, count: pieces.length, leaving: false, from: null, alphaFrom: 0, detailFrom: 0, start, seconds,
          quad: [0, 0, 0, 0, 0, 0], alpha: 0, detail: 0, bars: null, sheet: null,
        });
      }
    }
    for (const card of before) {
      if (card.alpha > 0.02) this.cards.push(this.leave(card));
    }
  }

  /** The card as it is now, on its way out. */
  private leave(card: Card): Card {
    return { ...card, leaving: true, from: card.quad, alphaFrom: card.alpha, detailFrom: card.detail };
  }

  /** The front card grows when it is from the same file. The others leave. */
  private startReading(piece: Piece) {
    const building = this.city.get(piece.file) ?? null;
    if (building) this.needed.add(building);
    const front = this.cards.find((card) => card.slot === 0 && !card.leaving && card.alpha > 0.5 && card.piece.file === piece.file);
    if (front) this.cards.splice(this.cards.indexOf(front), 1);
    this.placeCards([]);
    this.reading = {
      piece, building, from: front?.quad ?? null, sheet: front?.sheet ?? null, grown: this.oldReading !== null,
    };
    this.readingStart = this.time;
  }

  /** Light runs from the building of the function to the others. */
  private planStreets(pieces: Piece[]) {
    const from = this.city.get(pieces[0].file);
    if (!from) return;
    for (let i = 1; i < Math.min(pieces.length, MAX_CARDS); i++) {
      const to = this.city.get(pieces[i].file);
      if (!to || to === from || this.streets.some((street) => street.to === to)) continue;
      this.streets.push({ from, to, start: i * 0.28 - 0.15 });
    }
  }

  private openBuilding(piece: Piece) {
    const building = this.city.get(piece.file);
    if (!building || building.gap?.key === piece.key) return;
    building.gap = { key: piece.key, start: piece.start - 1, end: Math.min(piece.end, building.rows), open: 0, from: 0, goal: 1 };
  }

  /** The view this picture ends with. */
  private aim(): Pose {
    const { camera } = this;
    const { width, height, small } = camera;
    const { kind } = this.picture;
    if (kind === "wait") return WIDE;
    if (kind === "read") return this.poseFrom;
    const buildings = [...this.needed];
    const hasCards = this.cards.some((card) => !card.leaving);
    if (buildings.length === 0) return hasCards ? ASIDE : WIDE;

    if (kind === "open") {
      const [{ x0, x1, z0, z1, height: h }] = buildings;
      return { x: (x0 + x1) / 2, h: h * 0.42, d: (z0 + z1) / 2, zoom: 2.15, yaw: -0.42, tilt: 0.3, right: -0.27, down: 0.13 };
    }
    if (kind === "links") {
      if (small) return camera.fit(buildings, -0.42, 0.46, width * 0.86, height * 0.2, width * 0.5, height * 0.27);
      return camera.fit(buildings, -0.42, 0.46, width * 0.33, height * 0.42, width * 0.2, height * 0.6);
    }
    if (!hasCards) return camera.fit(buildings, -0.5, 0.5, width * 0.72, height * 0.62, width * 0.5, height * 0.6);
    if (small) return camera.fit(buildings, -0.5, 0.5, width * 0.8, height * 0.3, width * 0.5, height * 0.3);
    return camera.fit(buildings, -0.5, 0.5, width * 0.36, height * 0.5, width * 0.2, height * 0.56);
  }

  // ---- every frame

  /** The view at this moment. */
  private pose(): Pose {
    const { kind } = this.picture;
    const { age, poseFrom, poseGoal } = this;
    if (kind === "search" || kind === "used") {
      // First the whole city for the light, then closer to what was found.
      return blend(blend(poseFrom, WIDE, ease(age / 0.6)), poseGoal, ease((age - 0.85) / 1.05));
    }
    return blend(poseFrom, poseGoal, ease(age / 0.95));
  }

  /** Where the light is now. It rests at the edge when it has passed. */
  private lightX(): number {
    if (this.still) return EDGE;
    const { from, start, seconds } = this.light;
    return mix(from, EDGE, clamp((this.time - start) / seconds));
  }

  /** When the light gets to this place, in seconds of the picture. */
  private passes(x: number): number {
    const { from, start, seconds } = this.light;
    // The part behind the light follows quickly, from left to right.
    if (x <= from) return (0.25 * (x + EDGE)) / (2 * EDGE);
    return start - this.start + (seconds * (x - from)) / (EDGE - from);
  }

  private moveLight() {
    const { light } = this;
    if (light.again && light.goneAt === null && this.time > light.start + light.seconds + PAUSE) {
      light.from = -EDGE;
      light.start = this.time;
      light.seconds = WAIT_PASS;
    }
  }

  private moveBuildings() {
    const { age } = this;
    const { kind } = this.picture;
    const scans = kind === "search" || kind === "used";
    const lightX = this.lightX();
    for (const building of this.city.values()) {
      const { index, x0, x1, gap } = building;
      const stays = kind === "wait" || this.needed.has(building);
      let way = stays ? ease((age - 0.1) / 0.6) : ease((age - 0.05 - random(index) * 0.2) / 0.6);
      if (scans) way = ease((age - this.passes(x1) - random(index) * 0.12) / 0.55);
      building.up = mix(building.upFrom, stays ? 1 : 0, way);
      building.bright = mix(building.brightFrom, stays ? 0.9 : 0.2, way);
      if (kind === "wait") {
        // The lines of a file are brighter while the light is on it.
        building.bright = 0.5 + 0.4 * clamp(1 - Math.abs(lightX - (x0 + x1) / 2) / 0.3);
      } else if (scans && stays) {
        building.up += 0.05 * Math.sin(clamp((age - this.passes(x0)) / 0.4) * Math.PI);
      }

      if (!gap) continue;
      if (gap.goal === 1) gap.open = mix(gap.from, 1, 1 - Math.pow(1 - clamp((age - 0.5) / 0.4), 4));
      else gap.open = mix(gap.from, 0, ease(age / 0.5));
      if (gap.goal === 0 && gap.open <= 0.01) building.gap = null;
    }

    for (const hit of this.hits) {
      const since = age - this.passes(hit.building.x1);
      hit.alpha = clamp((since - 0.02) / 0.15);
      hit.size = clamp(since / 0.3) > 0 ? swell(since / 0.3) : 0;
    }
    for (const hit of this.oldHits) hit.alpha = hit.alphaFrom * (1 - clamp(age / 0.4));
    if (age > 0.4) {
      this.oldHits = [];
      this.oldStreets = [];
      this.oldReading = null;
    }
  }

  private draw() {
    const { g, camera, age } = this;
    const { width, height } = camera;
    const { kind } = this.picture;
    this.moveLight();
    this.moveBuildings();
    const pose = this.pose();
    camera.look(this.still ? pose : { ...pose, yaw: pose.yaw + Math.sin(this.clock * 0.38) * 0.045 });

    g.globalAlpha = 1;
    g.clearRect(0, 0, width, height);
    const covered = kind === "read" ? (this.reading?.grown ? 1 : ease(age / 0.7)) : 0;
    if (covered < 1) this.drawCity();
    if (covered > 0) {
      g.globalAlpha = covered;
      g.fillStyle = BLOCK;
      g.fillRect(0, 0, width, height);
    }

    for (const card of this.cards) moveCard(camera, card, age);
    this.cards = this.cards.filter((card) => !card.leaving || card.alpha > 0);
    // The front card is drawn last. Cards that leave are above the others.
    const order = [...this.cards].sort((a, b) => Number(a.leaving) - Number(b.leaving) || b.slot - a.slot);
    for (const card of order) drawCard(g, card, this.fonts);
    if (kind === "links") this.drawPulse();

    if (this.reading) {
      const seconds = this.still ? END : this.time - this.readingStart;
      drawReading(g, camera, this.fonts, this.reading, seconds, 1, this.still);
    }
    if (this.oldReading) {
      const seconds = this.time - this.oldReadingStart;
      drawReading(g, camera, this.fonts, this.oldReading, seconds, 1 - ease(age / 0.4), this.still);
    }
    g.globalAlpha = 1;
  }

  private drawCity() {
    const { g, camera, age, light } = this;
    drawGround(g, camera, this.city.values());

    // The buildings that are far away come first.
    const order: { building: Building; depth: number }[] = [];
    for (const building of this.city.values()) {
      if (building.up < 0.01) continue;
      camera.project((building.x0 + building.x1) / 2, 0, (building.z0 + building.z1) / 2);
      order.push({ building, depth: camera.depth });
    }
    order.sort((a, b) => b.depth - a.depth);
    const allHits = [...this.oldHits, ...this.hits];
    for (const { building } of order) {
      drawBuilding(g, camera, building);
      for (const hit of allHits) {
        if (hit.building === building) drawMatches(g, camera, hit);
      }
    }

    const gone = light.goneAt === null ? 0 : clamp((this.time - light.goneAt) / 0.3);
    drawLight(g, camera, this.lightX(), 1 - gone);
    drawCounts(g, camera, this.fonts.sans, this.oldHits);
    drawCounts(g, camera, this.fonts.sans, this.hits);
    for (const { from, to } of this.oldStreets) drawStreet(g, camera, from, to, 1, 1 - clamp(age / 0.3));
    for (const { from, to, start } of this.streets) drawStreet(g, camera, from, to, ease((age - start) / 0.6), 1);
  }

  /** A light that runs through the stack once: from the callers to the function, or from it to what it calls. */
  private drawPulse() {
    const { g, camera, cards } = this;
    const way = (this.age - 1.75) / 0.7;
    if (way <= 0 || way >= 1.35) return;
    g.globalCompositeOperation = "lighter";
    g.strokeStyle = "#bfe0ff";
    g.lineWidth = 2.5;
    g.shadowColor = "#8cc8ff";
    g.shadowBlur = 22;
    for (const { slot, count, leaving } of cards) {
      if (leaving || count < 2) continue;
      const turn = this.picture.callers ? count - 1 - slot : slot;
      const bright = clamp(1 - Math.abs(way * 3.2 - turn) / 0.9);
      if (bright <= 0) continue;
      const [x, top, bottom, right] = slotQuad(camera, slot, count);
      g.globalAlpha = bright * 0.9;
      g.beginPath();
      // Of a card behind another one only the top is seen.
      const below = slot > 0 ? slotQuad(camera, slot - 1, count)[1] : bottom;
      g.roundRect(x, top, right - x, below - top, 12);
      g.stroke();
    }
    g.shadowBlur = 0;
    g.globalCompositeOperation = "source-over";
  }
}
