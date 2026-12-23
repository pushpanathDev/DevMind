import { useEffect, useLayoutEffect, useRef, useState } from "react";

/** The reader counts as "at the bottom" within this distance. */
const NEAR_BOTTOM_PX = 48;
/** Space above the question: the top padding of the box. */
const TOP_SPACE_PX = 28;

/** Opens a chat at its end. A new question goes to the top and stays there while its answer arrives. */
export function useQuestionScroll() {
  const boxRef = useRef<HTMLDivElement>(null);
  /** The latest question with its answer. */
  const latestRef = useRef<HTMLElement>(null);
  /** Questions asked in this visit. From the first one on, the latest turn is as high as the box. */
  const [asked, setAsked] = useState(0);
  const [atBottom, setAtBottom] = useState(true);

  const jumpToLatest = () => {
    const box = boxRef.current;
    if (box) box.scrollTop = box.scrollHeight;
  };

  const checkBottom = () => {
    const box = boxRef.current;
    if (box) setAtBottom(box.scrollHeight - box.scrollTop - box.clientHeight < NEAR_BOTTOM_PX);
  };

  useLayoutEffect(() => {
    const box = boxRef.current;
    const latest = latestRef.current;
    if (asked === 0) jumpToLatest();
    else if (box && latest) {
      box.scrollTop += latest.getBoundingClientRect().top - box.getBoundingClientRect().top - TOP_SPACE_PX;
    }
  }, [asked]);

  // The text can grow below the view without a scroll event.
  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const observer = new ResizeObserver(checkBottom);
    observer.observe(box);
    observer.observe(box.firstElementChild!);
    return () => observer.disconnect();
  }, []);

  const showQuestion = () => setAsked((count) => count + 1);

  return { boxRef, latestRef, fillsBox: asked > 0, atBottom, checkBottom, jumpToLatest, showQuestion };
}
