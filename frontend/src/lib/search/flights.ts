import { clamp, ease, mix } from "../film/draw";

const MAX_FLIGHTS = 6;
const FLIGHT_MS = 700;
/** Citations that arrive together set off one after another. */
const APART_MS = 140;

interface Flight {
  /** The real citation, invisible but in its place, and the copy that flies. */
  chip: HTMLElement;
  copy: HTMLElement;
  start: number;
}

/** Is it inside the visible part of the conversation? */
function isVisible(element: Element): boolean {
  const box = element.closest("[data-conversation]")?.getBoundingClientRect();
  const { top, bottom } = element.getBoundingClientRect();
  return box !== undefined && top >= box.top && bottom <= box.bottom;
}

/** Lets the first citations of a running answer fly from the stack of cards into their places. */
export class CitationFlights {
  /** Citations that have been in the text. They never fly again. */
  private seen = 0;
  private flights: Flight[] = [];
  private stack: Element | null = null;
  private frameId = 0;

  /** Called after every change of the text. live: the answer is being written. */
  check(text: HTMLElement, stack: Element | null, live: boolean) {
    const chips = text.querySelectorAll<HTMLElement>("[data-citation]");
    const first = this.seen;
    this.seen = Math.max(first, chips.length);
    if (!live || !stack || first >= Math.min(chips.length, MAX_FLIGHTS)) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !isVisible(stack)) return;

    this.stack = stack;
    const now = performance.now();
    for (let i = first; i < Math.min(chips.length, MAX_FLIGHTS); i++) {
      const chip = chips[i];
      if (!isVisible(chip)) continue;
      const copy = chip.cloneNode(true) as HTMLElement;
      copy.inert = true;
      copy.removeAttribute("data-citation");
      Object.assign(copy.style, {
        position: "fixed", left: "0", top: "0", zIndex: "5", margin: "0", maxWidth: "none", opacity: "0",
        width: `${chip.getBoundingClientRect().width}px`,
        background: "#15293b", boxShadow: "0 0 34px rgba(140,200,255,.5)", willChange: "transform",
      });
      document.body.append(copy);
      // Not hidden, only invisible: a click on its place works from the start.
      chip.style.opacity = "0";
      this.flights.push({ chip, copy, start: now + (i - first) * APART_MS });
    }
    if (!this.frameId && this.flights.length > 0) this.frameId = requestAnimationFrame(this.frame);
  }

  stop() {
    cancelAnimationFrame(this.frameId);
    this.frameId = 0;
    for (const flight of this.flights) this.land(flight);
    this.flights = [];
  }

  private land({ chip, copy }: Flight) {
    chip.style.opacity = "";
    copy.remove();
  }

  /** Both ends are read again for every picture, because the text around them moves. */
  private frame = (now: number) => {
    this.frameId = 0;
    const from = this.stack!.getBoundingClientRect();
    const flying: Flight[] = [];
    for (const flight of this.flights) {
      const { chip, copy, start } = flight;
      const t = (now - start) / FLIGHT_MS;
      if (t >= 1 || !chip.isConnected) {
        this.land(flight);
        continue;
      }
      flying.push(flight);
      const to = chip.getBoundingClientRect();
      const way = ease(t);
      const arc = Math.sin(way * Math.PI);
      // The copy grows around its middle.
      const x = mix(from.left + from.width / 2, to.left + to.width / 2, way) - to.width / 2 + arc * 26;
      const y = mix(from.top + from.height / 2, to.top + to.height / 2, way) - to.height / 2;
      copy.style.transform = `translate(${x}px, ${y}px) scale(${mix(0.4, 1, way) + arc * 0.16})`;
      copy.style.opacity = String(clamp(t * 8));
    }
    this.flights = flying;
    if (flying.length > 0) this.frameId = requestAnimationFrame(this.frame);
  };
}
