import type { Camera } from "./camera";
import type { Line } from "./data";
import type { Marks } from "./draw";
import type { Globe } from "./globe";

/** How many pieces the backend has worked through in its longest step. */
export interface Learned {
  done: number;
  total: number;
}

/** What every scene can use. */
export interface Film {
  g: CanvasRenderingContext2D;
  /** The font of the page. */
  font: string;
  camera: Camera;
  globe: Globe;
  /** Seconds since the film was opened. */
  clock: number;
  /** 1, and falling to 0 just before the next scene starts. */
  leaving: number;
  /** Without motion: only end pictures. */
  still: boolean;
  /** The repo is ready, so no more data will come. */
  ready: boolean;
  learned: Learned | null;
  /** The share of the dots that is lit in the wait for the directions. */
  lit: number;
  /** The ball was shown before the directions were known. */
  waited: boolean;
  say: (caption: string) => void;
}

/**
 * One scene. t is its time in seconds, which stops while it waits for data; age never stops.
 * Each line of code moves from its last place to its place in goal.
 */
export interface Scene {
  goal: Marks;
  /** Lines of code are thin strokes, otherwise small squares. */
  strokes: boolean;
  /** Seconds for the way from the scene before, and when each line sets off. Null: goal is followed at once. */
  blend: number | null;
  delay: (line: Line) => number;
  /** The number the counter reaches. */
  total: number;
  /** How bright the marks are. */
  fade: number;
  /** How far the counter is, 0 to 1. */
  progress: (t: number) => number;
  enter?: () => void;
  move: (t: number, age: number) => void;
  /** Drawn below and above the lines of code. */
  under: (t: number, age: number) => void;
  over: (t: number, age: number) => void;
}

/** The caption of each scene, after its number. */
export const UNITS = [
  "files copied from GitHub",
  "lines of code read",
  "pieces, one for each function or class",
  "pieces placed next to similar code",
  "calls between functions",
];
