import { useEffect, useState } from "react";
import { chooseScene, type Scene } from "@/lib/searchScenes";
import type { ChatMessage } from "@/lib/types";

/** Shows the steps of a running answer one after another. */
export function useSearchScene(answer: ChatMessage): Scene {
  const [shown, setShown] = useState({ step: -1, since: 0 });

  // The timer is cleared when the answer changes, ends or leaves the page.
  useEffect(() => {
    const { nextInMs } = chooseScene(answer, shown.step, performance.now() - shown.since);
    if (nextInMs === null) return;
    const timer = setTimeout(() => setShown({ step: shown.step + 1, since: performance.now() }), nextInMs);
    return () => clearTimeout(timer);
  }, [answer, shown]);

  return chooseScene(answer, shown.step, 0);
}
