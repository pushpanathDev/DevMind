import { useEffect, useLayoutEffect, useRef } from "react";
import type { SourceSelection } from "@/lib/sources";

interface Options {
  /** The scrolling box of the chat. */
  boxRef: React.RefObject<HTMLDivElement | null>;
  /** The code is a column of the page, not a sheet over it. */
  wide: boolean;
  source: SourceSelection | null;
  onSourceChange: (source: SourceSelection | null) => void;
}

/** Opens and closes the code. The clicked citation keeps its place on the screen and gets the focus back. */
export function useCodePanel({ boxRef, wide, source, onSourceChange }: Options) {
  const triggerRef = useRef<HTMLElement | null>(null);
  /** Where the citation was on the screen before the columns changed. */
  const topRef = useRef<number | null>(null);

  const rememberPlace = () => {
    const box = boxRef.current?.getBoundingClientRect();
    const top = triggerRef.current?.getBoundingClientRect().top;
    topRef.current = box && top !== undefined && top >= box.top && top <= box.bottom ? top : null;
  };

  useLayoutEffect(() => {
    const box = boxRef.current;
    const trigger = triggerRef.current;
    if (topRef.current !== null && box && trigger) {
      box.scrollTop += trigger.getBoundingClientRect().top - topRef.current;
    }
    topRef.current = null;
  }, [source, boxRef]);

  const openCode = (next: SourceSelection, trigger: HTMLElement) => {
    triggerRef.current = trigger;
    rememberPlace();
    trigger.focus({ preventScroll: true });
    onSourceChange(next);
  };

  const closeCode = () => {
    rememberPlace();
    onSourceChange(null);
    triggerRef.current?.focus({ preventScroll: true });
  };

  // The sheet closes itself on Escape. Other dialogs and menus come first.
  useEffect(() => {
    if (!source || !wide) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog[open]")) return;
      closeCode();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  });

  // Another chat starts without open code.
  useEffect(() => () => onSourceChange(null), [onSourceChange]);

  return { openCode, closeCode };
}
