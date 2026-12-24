/** Colours 0-9; 10-19 are the same colours drawn faintly, for what is far away. */
const TEN_COLORS = ["#59606c", "#c4c9d2", "#8cc8ff", "#548cff", "#ff8a6e", "#e6c08a", "#d5b3ee", "#e0709c", "#7fd6d0", "#f3f0e8"];
export const COLORS = [...TEN_COLORS, ...TEN_COLORS];
export const GREY = 0;
export const BLUE = 2;
export const AMBER = 5;
export const WHITE = 9;
export const FAINT = 10;
/** The colour of each group of similar code. */
export const GROUPS = [3, 4, 5, 6, 7, 8, 9];

export const GOLDEN = 2.399963;

export const clamp = (t: number) => Math.max(0, Math.min(1, t));
export const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/** Slow start and slow end. */
export function ease(t: number): number {
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

/** The same number always gives the same result, from 0 to 1. */
export function random(n: number): number {
  const x = Math.sin(n * 127.1 + 11.7) * 43758.5453;
  return x - Math.floor(x);
}

/** Which of n examples is on at this time, and how visible it is. Number -1 before the first one. */
export function cycle(t: number, start: number, each: number, n: number): [number, number] {
  if (t < start || !n) return [-1, 0];
  const turn = (t - start) / each;
  const seconds = (turn % 1) * each;
  return [Math.floor(turn) % n, Math.min(clamp((seconds - 0.75) / 0.5), clamp((each - seconds) / 0.35))];
}

/** One mark for each line of code: x, y, width, height, the change of y along a stroke, and the colour. */
export interface Marks {
  x: Float32Array;
  y: Float32Array;
  w: Float32Array;
  h: Float32Array;
  v: Float32Array;
  c: Uint8Array;
}

export function blankMarks(count: number): Marks {
  return {
    x: new Float32Array(count),
    y: new Float32Array(count),
    w: new Float32Array(count),
    h: new Float32Array(count),
    v: new Float32Array(count),
    c: new Uint8Array(count),
  };
}

export function copyMarks(to: Marks, from: Marks) {
  to.x.set(from.x);
  to.y.set(from.y);
  to.w.set(from.w);
  to.h.set(from.h);
  to.v.set(from.v);
  to.c.set(from.c);
}
