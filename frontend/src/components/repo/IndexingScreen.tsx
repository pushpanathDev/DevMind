import { useRef, useState } from "react";
import Link from "next/link";
import { Logo } from "@/components/Logo";
import type { RepoFilm } from "@/hooks/useRepoFilm";
import type { IndexCounts } from "@/hooks/useRepoStatus";
import type { FilmPlayer, FilmView } from "@/lib/film/player";
import type { Learned } from "@/lib/film/scene";
import { GROUND, canPlay, filmParts } from "@/lib/film/schedule";
import type { FilmData, Repo } from "@/lib/types";
import { FilmStage } from "./FilmStage";

/** One step for each scene of the film, in the order of the step index from useRepoStatus. */
const STEPS = [
  { name: "Copy", note: "Folders and files become a plan", unit: "files" },
  { name: "Read", note: "Every file rises, line by line", unit: "lines" },
  { name: "Split", note: "Each function becomes its own card", unit: "pieces" },
  { name: "Learn", note: "Similar code turns the same way", unit: "placed" },
  { name: "Connect", note: "Calls join it all together", unit: "calls" },
];

type StepState = "todo" | "working" | "done";

interface StepProps {
  name: string;
  note: string;
  state: StepState;
  result: string;
  /** Null while the scene cannot be replayed. */
  onReplay: (() => void) | null;
}

function StepRow({ name, note, state, result, onReplay }: StepProps) {
  return (
    <li aria-current={state === "working" ? "step" : undefined}>
      <button
        type="button"
        disabled={!onReplay}
        onClick={onReplay ?? undefined}
        className="grid w-full grid-cols-[1fr_auto] border-t border-dm-border py-3 text-left"
      >
        <span className={`text-xl font-semibold leading-[1.3] tracking-[-0.015em] ${state === "todo" ? "text-[#6f7682]" : ""}`}>
          {name}
        </span>
        <span className={`self-center text-[15px] tabular-nums ${state === "working" ? "text-dm-accent" : "text-dm-text-2"}`}>
          {state === "working" ? "Working" : state === "done" && result}
        </span>
        <span className="col-span-2 text-sm text-dm-text-3">{note}</span>
      </button>
    </li>
  );
}

/** The result of each step as the film counts it. */
function filmTotals(film: FilmData | null): number[] {
  let lines = 0;
  for (const file of film?.files ?? []) lines += file.n;
  const pieces = film?.pieces?.length ?? 0;
  return [film?.files?.length ?? 0, lines, pieces, pieces, film?.edges?.length ?? 0];
}

interface Props {
  repo: Repo;
  /** Null while the current step is not known. */
  activeStep: number | null;
  counts: IndexCounts;
  learned: Learned | null;
  film: RepoFilm;
  onOpenChat: () => void;
}

/** A repo that is queued, being read, or just finished: its film and the steps. */
export function IndexingScreen({ repo, activeStep, counts, learned, film, onOpenChat }: Props) {
  const playerRef = useRef<FilmPlayer | null>(null);
  const [view, setView] = useState<FilmView>({ scene: GROUND, done: false, waiting: false });
  const [broken, setBroken] = useState(false);

  const ready = repo.status === "ready";
  const pending = repo.status === "pending";
  const playing = view.scene !== GROUND;
  const parts = filmParts(film.data);
  const totals = filmTotals(film.data);
  // The last event can be missed, so a finished repo shows its saved totals.
  const saved = [
    ready ? repo.file_count : counts.files,
    null,
    ready ? repo.chunk_count : counts.chunks,
    null,
    ready ? repo.edge_count ?? null : counts.callLinks,
  ];

  let note = "You can leave, reading continues.";
  if (ready) note = "Ready for your questions.";
  else if (pending) note = "In the queue, starts shortly.";

  const stateOf = (index: number): StepState => {
    if (playing) {
      if (index < view.scene || (index === view.scene && view.done)) return "done";
      if (index === view.scene) return "working";
      // The film has nothing more to show for now: the backend says the rest.
      if (!view.waiting) return "todo";
      if (ready) return "done";
      return index === view.scene + 1 ? "working" : "todo";
    }
    if (ready) return "done";
    if (pending || activeStep === null) return "todo";
    if (!film.missing && !broken) return index === 0 ? "working" : "todo";
    if (index < activeStep) return "done";
    return index === activeStep ? "working" : "todo";
  };

  const resultOf = (index: number): string => {
    if (playing && index <= view.scene) return `${totals[index].toLocaleString()} ${STEPS[index].unit}`;
    const total = saved[index];
    return total === null ? "Done" : `${total.toLocaleString()} ${STEPS[index].unit}`;
  };

  const canReplay = (index: number) => ready && playing && canPlay(index, parts);

  return (
    <main className="flex flex-col lg:grid lg:h-screen lg:min-h-[560px] lg:grid-cols-[340px_minmax(0,1fr)]">
      <section className="flex min-w-0 flex-col px-[18px] pb-8 pt-5 lg:overflow-y-auto lg:border-r lg:border-dm-border lg:px-[26px] lg:py-7">
        <div className="mb-6 flex items-center justify-between gap-3">
          <Link href="/" className="flex min-h-11 items-center transition-colors hover:text-dm-text-2">
            <Logo />
          </Link>
          <Link href="/" className="flex min-h-11 items-center text-[15px] text-dm-text-2 transition-colors hover:text-dm-text-1">
            Repositories
          </Link>
        </div>

        <h1 className="break-words text-[34px] font-bold leading-[1.05] tracking-[-0.03em]">{repo.name}</h1>
        <p role="status" className="mb-[18px] mt-2 text-dm-text-2">{note}</p>

        <ol aria-label="Steps">
          {STEPS.map((step, index) => (
            <StepRow
              key={step.name}
              name={step.name}
              note={step.note}
              state={stateOf(index)}
              result={resultOf(index)}
              onReplay={canReplay(index) ? () => playerRef.current?.jump(index) : null}
            />
          ))}
        </ol>

        <div className="mt-5 flex items-center gap-4 lg:mt-auto lg:pt-5">
          <button
            type="button"
            onClick={onOpenChat}
            disabled={!ready}
            className="min-h-12 flex-1 rounded-xl bg-dm-text-1 px-3 font-bold text-dm-base transition-opacity hover:opacity-90 disabled:opacity-30"
          >
            Ask the first question
          </button>
          {ready && playing && (
            <button
              type="button"
              onClick={() => playerRef.current?.play()}
              className="min-h-12 whitespace-nowrap text-[15px] text-dm-text-2 transition-colors hover:text-dm-text-1 motion-reduce:hidden"
            >
              Watch again
            </button>
          )}
        </div>
      </section>

      <FilmStage
        data={film.data}
        status={repo.status}
        openedLate={film.openedLate}
        learned={learned}
        playerRef={playerRef}
        onView={setView}
        onBroken={setBroken}
      />
    </main>
  );
}
