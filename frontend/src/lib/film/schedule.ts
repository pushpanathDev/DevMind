import type { FilmData, RepoStatus } from "../types";
import type { FilmView } from "./player";

/** The scenes in their order. GROUND is the empty grid before the first one. */
export const GROUND = -1;
export const COPY = 0;
export const READ = 1;
export const SPLIT = 2;
export const LEARN = 3;
export const CONNECT = 4;

/** How long each scene stays. The last one stays for good. */
export const SCENE_SECONDS = [3.7, 4.9, 5.6, 7, Infinity];

/** Which parts of the data are there. */
export interface FilmParts {
  files: boolean;
  pieces: boolean;
  /** Where each piece points by its meaning. */
  directions: boolean;
  /** Where each piece sits on the globe. */
  places: boolean;
  calls: boolean;
}

export function filmParts(data: FilmData | null): FilmParts {
  const pieces = data?.pieces ?? [];
  return {
    files: (data?.files ?? []).length > 0,
    pieces: pieces.length > 0,
    directions: pieces.length > 0 && pieces.every((piece) => piece.v),
    places: pieces.length > 0 && pieces.every((piece) => piece.o),
    // A repo without calls has an empty list.
    calls: Array.isArray(data?.edges),
  };
}

export function canPlay(scene: number, parts: FilmParts): boolean {
  if (scene === COPY) return parts.files;
  if (scene === CONNECT) return parts.files && parts.pieces && parts.places && parts.calls;
  return parts.files && parts.pieces;
}

export function latestScene(parts: FilmParts): number {
  let scene = CONNECT;
  while (scene > GROUND && !canPlay(scene, parts)) scene--;
  return scene;
}

interface Moment {
  /** The scene on the screen and the seconds it has been there, without the time it waited for data. */
  scene: number;
  seconds: number;
  parts: FilmParts;
  status: RepoStatus;
  /** The page was opened when the backend was already past the first step. */
  openedLate: boolean;
}

/** The scene that belongs on the screen now. */
export function nextScene({ scene, seconds, parts, status, openedLate }: Moment): number {
  if (status === "pending") return GROUND;
  if (scene === GROUND) {
    if (openedLate) return latestScene(parts);
    return canPlay(COPY, parts) ? COPY : GROUND;
  }
  if (scene === CONNECT || seconds < SCENE_SECONDS[scene]) return scene;
  return canPlay(scene + 1, parts) ? scene + 1 : scene;
}

export type StepState = "waiting" | "current" | "done";

/** What decides the state of the five steps beside the film. */
export interface StepsMoment {
  view: FilmView;
  ready: boolean;
  pending: boolean;
  /** The step the backend is at. Null while it is not known. */
  activeStep: number | null;
  /** There is no film: the repo has no data for it, or its code could not be loaded. */
  noFilm: boolean;
}

/** A step for each scene. It follows the film, and without a film the backend. */
export function stepState(index: number, { view, ready, pending, activeStep, noFilm }: StepsMoment): StepState {
  let current: number;
  if (view.scene !== GROUND) {
    if (view.replay) return index === view.scene ? "current" : "done";
    // The film has reached its end.
    if (view.over && view.last && (ready || view.scene === CONNECT)) return "done";
    current = view.over ? view.scene + 1 : view.scene;
  } else {
    if (ready) return "done";
    if (pending || activeStep === null) return "waiting";
    // The film is still to come: it starts with the first step.
    current = noFilm ? activeStep : COPY;
  }
  if (index === current) return "current";
  return index < current ? "done" : "waiting";
}
