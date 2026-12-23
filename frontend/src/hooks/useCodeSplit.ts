import { useLayoutEffect, useRef } from "react";
import { effectiveShare } from "@/lib/codeSplit";

/** Puts the share of the code side into a CSS variable of the box. The page follows it without a render. */
export function useCodeSplit(share: number, bigger: boolean, hidden: boolean) {
  const boxRef = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    const apply = () => box.style.setProperty("--code-share", String(effectiveShare(box.clientWidth, share, bigger)));
    apply();
    const observer = new ResizeObserver(apply);
    observer.observe(box);
    return () => observer.disconnect();
  }, [share, bigger, hidden]);

  return boxRef;
}
