/** Where the gap between the conversation and the code side is. All sizes are in pixels. */
export const DEFAULT_SHARE = 0.54;
export const GAP_PX = 8;
export const MIN_CHAT_PX = 420;
export const MIN_CODE_PX = 380;
/** Dragging this far past the limit of the code side hides it. */
export const HIDE_PAST_PX = 120;
/** One press of an arrow key moves the gap by 2 % of the width. */
export const KEY_STEP = 0.02;

/** The share of the code side, and what the reader can do with it. */
export interface CodeLayout {
  hidden: boolean;
  /** The code side is as wide as the limits allow. */
  bigger: boolean;
  /** The share of the width that the reader chose, 0 to 1. */
  share: number;
  onHiddenChange: (hidden: boolean) => void;
  onBiggerChange: (bigger: boolean) => void;
  onShareChange: (share: number) => void;
  onShareReset: () => void;
}

/** The smallest and the largest share of the code side. In a window that is too narrow for both limits they are the same. */
export function codeLimits(width: number): { min: number; max: number } {
  const room = width - GAP_PX;
  if (room < MIN_CHAT_PX + MIN_CODE_PX) return { min: DEFAULT_SHARE, max: DEFAULT_SHARE };
  return { min: MIN_CODE_PX / room, max: (room - MIN_CHAT_PX) / room };
}

/** The share that is shown: the chosen one within the limits, or the largest one. */
export function effectiveShare(width: number, share: number, bigger: boolean): number {
  const { min, max } = codeLimits(width);
  if (bigger) return max;
  return Math.min(max, Math.max(min, share));
}

/** The split while the gap is dragged. codeWidth is the width that the pointer asks for. */
export function dragSplit(width: number, codeWidth: number): { share: number; hide: boolean } {
  const { min, max } = codeLimits(width);
  if (min === max) return { share: DEFAULT_SHARE, hide: false };
  const share = Math.min(max, Math.max(min, codeWidth / (width - GAP_PX)));
  return { share, hide: codeWidth < MIN_CODE_PX - HIDE_PAST_PX };
}

/** The share after a key on the gap, or null for a key that does nothing. Left moves the gap to the left. */
export function keySplit(width: number, share: number, key: string): number | null {
  const { min, max } = codeLimits(width);
  const now = effectiveShare(width, share, false);
  switch (key) {
    case "ArrowLeft":
      return Math.min(max, now + KEY_STEP);
    case "ArrowRight":
      return Math.max(min, now - KEY_STEP);
    case "Home":
      return max;
    case "End":
      return min;
    case "Enter":
      return effectiveShare(width, DEFAULT_SHARE, false);
    default:
      return null;
  }
}
