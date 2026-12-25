import { useEffect, useRef, useState } from "react";
import type { FilmInput, FilmPlayer, FilmView } from "@/lib/film/player";

interface Props extends FilmInput {
  /** The page uses it to replay a scene. Null until the film code is loaded. */
  playerRef: React.RefObject<FilmPlayer | null>;
  /** The number of a scene and how far it is, with every frame. */
  onStep: (scene: number, count: string, fill: number) => void;
  onView: (view: FilmView) => void;
  /** The film code could not be loaded. */
  onBroken: (broken: boolean) => void;
}

/** The canvas of the film with its counter and caption. The film code is loaded only here. */
export function FilmStage({ data, status, openedLate, learned, copying, playerRef, onStep, onView, onBroken }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  /** The player writes the number itself, because it changes with every frame. */
  const counterRef = useRef<HTMLElement>(null);
  const inputRef = useRef<FilmInput>({ data, status, openedLate, learned, copying });
  const dragRef = useRef<{ x: number; y: number } | null>(null);
  const [caption, setCaption] = useState("");

  useEffect(() => {
    inputRef.current = { data, status, openedLate, learned, copying };
    playerRef.current?.update(inputRef.current);
  }, [data, status, openedLate, learned, copying, playerRef]);

  useEffect(() => {
    let cancelled = false;
    import("@/lib/film/player")
      .then(({ FilmPlayer }) => {
        if (cancelled || !canvasRef.current || !counterRef.current) return;
        playerRef.current = new FilmPlayer(canvasRef.current, counterRef.current, onStep, onView, setCaption);
        playerRef.current.update(inputRef.current);
      })
      .catch(() => onBroken(true));
    return () => {
      cancelled = true;
      playerRef.current?.stop();
      playerRef.current = null;
    };
  }, [playerRef, onStep, onView, onBroken]);

  const handleDown = (event: React.PointerEvent<HTMLElement>) => {
    dragRef.current = { x: event.clientX, y: event.clientY };
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handleMove = (event: React.PointerEvent<HTMLElement>) => {
    if (!dragRef.current) return;
    playerRef.current?.turn(event.clientX - dragRef.current.x, event.clientY - dragRef.current.y);
    dragRef.current = { x: event.clientX, y: event.clientY };
  };

  const handleUp = () => {
    dragRef.current = null;
  };

  return (
    <section
      aria-label="Film of the code"
      onPointerDown={handleDown}
      onPointerMove={handleMove}
      onPointerUp={handleUp}
      onPointerCancel={handleUp}
      className="relative -order-1 h-[60vh] min-w-0 cursor-grab touch-pan-y overflow-hidden bg-glow-film lg:order-none lg:h-auto"
    >
      <canvas ref={canvasRef} role="img" aria-label="Animated picture of the repository's code" className="absolute inset-0 h-full w-full" />
      <div className="pointer-events-none absolute inset-x-[18px] bottom-[22px] flex flex-col items-start lg:inset-x-7">
        {/* Above the caption, so that a growing number does not move it. On wide screens the steps beside the film show it. */}
        <strong ref={counterRef} className="text-[32px] font-semibold leading-[1.2] tracking-[-0.03em] lg:hidden" />
        <span aria-live="polite" className="min-w-0 text-dm-text-2 [overflow-wrap:anywhere]">{caption}</span>
      </div>
    </section>
  );
}
