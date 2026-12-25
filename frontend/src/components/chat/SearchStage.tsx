import { useEffect, useRef } from "react";
import type { SearchInput, SearchPlayer } from "@/lib/search/player";
import type { Scene } from "@/lib/searchScenes";
import type { ChatMessage, CityFile } from "@/lib/types";

interface Props {
  answer: ChatMessage;
  scene: Scene;
  city: CityFile[] | null;
}

/** The animated picture of the search. Its code is loaded only here. The title row says the same in words. */
export function SearchStage({ answer, scene, city }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const playerRef = useRef<SearchPlayer | null>(null);
  const inputRef = useRef<SearchInput | null>(null);

  const { picture, busy } = scene;
  const step = answer.agent_steps?.[scene.step] ?? null;
  const contexts = answer.contexts;

  useEffect(() => {
    inputRef.current = { picture, step, contexts: contexts ?? [], city, busy };
    playerRef.current?.update(inputRef.current);
  }, [picture, step, contexts, city, busy]);

  useEffect(() => {
    let cancelled = false;
    import("@/lib/search/player")
      .then(({ SearchPlayer }) => {
        if (cancelled || !canvasRef.current || !inputRef.current) return;
        playerRef.current = new SearchPlayer(canvasRef.current);
        playerRef.current.update(inputRef.current);
      })
      // Without the animation the title row still tells what happens.
      .catch(() => {});
    return () => {
      cancelled = true;
      playerRef.current?.stop();
      playerRef.current = null;
    };
  }, []);

  return <canvas ref={canvasRef} aria-hidden="true" className="block h-[300px] w-full sm:h-[340px]" />;
}
