import { useCallback, useRef, useState } from "react";
import Link from "next/link";
import { Logo } from "@/components/Logo";
import { PathText } from "@/components/PathText";
import type { RepoFilm } from "@/hooks/useRepoFilm";
import type { IndexCounts } from "@/hooks/useRepoStatus";
import type { FilmPlayer, FilmView } from "@/lib/film/player";
import type { Learned } from "@/lib/film/scene";
import { GROUND, canPlay, filmParts, stepState, type StepState } from "@/lib/film/schedule";
import type { FilmData, Repo } from "@/lib/types";
import { FilmStage } from "./FilmStage";

/** One step for each scene of the film, in the order of the step index from useRepoStatus. */
const STEPS = [
  { name: "Copy", note: "Folders and files become a plan", unit: "files" },
  { name: "Read", note: "Every file rises, line by line", unit: "lines" },
  { name: "Split", note: "Functions and small classes become cards", unit: "pieces" },
  { name: "Learn", note: "Similar code turns the same way", unit: "placed" },
  { name: "Connect", note: "Calls join it all together", unit: "calls" },
];

interface StepProps {
  /** The film writes the number and --fill into the row. */
  ref: React.Ref<HTMLLIElement>;
  name: string;
  note: string;
  unit: string;
  state: StepState;
  /** The scene on the screen is the one of this step. */
  inFilm: boolean;
  result: string;
  /** Null while the scene cannot be replayed. */
  onReplay: (() => void) | null;
}

const DOTS: Record<StepState, string> = {
  waiting: "border-2 border-[#4a515d] bg-dm-base",
  current: "border-2 border-dm-accent bg-dm-base shadow-[0_0_0_3px_rgba(140,200,255,.18),0_0_12px_rgba(140,200,255,.55)]",
  done: "border-[3px] border-dm-base bg-dm-accent",
};

/** One step on the timeline: its dot, the line down to the next dot, and its text. */
function TimelineStep({ ref, name, note, unit, state, inFilm, result, onReplay }: StepProps) {
  const current = state === "current";
  let fill = "scale-y-0";
  if (state === "done") fill = "scale-y-100 transition-transform duration-500";
  else if (current && inFilm) fill = "[transform:scaleY(var(--fill,0))]";

  return (
    <li ref={ref} aria-current={current ? "step" : undefined} className="relative">
      <span aria-hidden="true" className="pointer-events-none absolute -bottom-[22px] left-[15px] top-[22px] w-0.5 bg-[#232932] [li:last-child>&]:hidden">
        <span className={`absolute inset-0 origin-top bg-gradient-to-b from-[#548cff] to-[#8cc8ff] ${fill}`} />
      </span>
      <button
        type="button"
        disabled={!onReplay}
        onClick={onReplay ?? undefined}
        className="group flex min-h-11 w-full items-start gap-1.5 rounded-lg px-2 text-left -outline-offset-2"
      >
        <span aria-hidden="true" className={`relative mt-3.5 h-4 w-4 flex-shrink-0 rounded-full ${DOTS[state]}`} />
        <span className="min-w-0 flex-1 rounded-lg px-2 py-[9px] transition-colors group-enabled:group-hover:bg-dm-elevated">
          <span className="flex items-baseline justify-between gap-3">
            <span className={`text-xl font-semibold leading-[1.3] tracking-[-0.015em] ${state === "waiting" ? "text-[#6f7682]" : ""}`}>
              {name}
            </span>
            <span className="text-[15px] text-dm-text-2">{state === "done" && result}</span>
          </span>
          <span
            className={`grid transition-[grid-template-rows,visibility] duration-300 ${current ? "grid-rows-[1fr]" : "invisible grid-rows-[0fr]"}`}
          >
            <span className="block min-h-0 overflow-hidden">
              <span className={`items-baseline gap-2 pt-1 ${inFilm ? "flex" : "hidden"}`}>
                <span data-count="" className="text-[34px] font-semibold leading-[1.2] tracking-[-0.03em]" />
                <span className="text-dm-text-2">{unit}</span>
              </span>
              <span className="block pt-0.5 text-sm text-dm-text-3">{note}</span>
            </span>
          </span>
        </span>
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
  const [view, setView] = useState<FilmView>({ scene: GROUND, over: false, last: false, replay: false });
  const [broken, setBroken] = useState(false);
  const rowRefs = useRef<(HTMLLIElement | null)[]>([]);

  /** Written to the page directly, because both change with every frame. */
  const writeStep = useCallback((scene: number, count: string, fill: number) => {
    const row = rowRefs.current[scene];
    const number = row?.querySelector("[data-count]");
    if (!row || !number) return;
    row.style.setProperty("--fill", String(fill));
    if (number.textContent !== count) number.textContent = count;
  }, []);

  const ready = repo.status === "ready";
  const pending = repo.status === "pending";
  const playing = view.scene !== GROUND;
  const parts = filmParts(film.data);
  // totals, saved and counted have one place for each step, in the order of STEPS.
  const totals = filmTotals(film.data);
  // The last event can be missed, so a finished repo shows its saved totals.
  const saved = [
    ready ? repo.file_count : counts.files,
    null,
    ready ? repo.chunk_count : counts.chunks,
    null,
    ready ? repo.edge_count ?? null : counts.callLinks,
  ];

  let note = "A repo the size of Flask takes about 3 minutes. You can leave, reading continues.";
  if (ready) note = "Ready for your questions.";
  else if (pending) note = "In the queue, starts shortly.";

  const moment = { view, ready, pending, activeStep, noFilm: film.missing || broken };
  // No later step has been reported, so the repo is still being copied.
  const copying = repo.status === "indexing" && !film.data && !film.missing && (activeStep ?? 0) === 0;

  /** The steps the film has a total for. */
  const counted = [parts.files, parts.files, parts.pieces, parts.pieces, parts.calls];
  const resultOf = (index: number): string => {
    const total = playing && counted[index] ? totals[index] : saved[index];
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

        <h1 className="break-words text-[34px] font-bold leading-[1.05] tracking-[-0.03em]"><PathText text={repo.name} /></h1>
        <p role="status" className="mb-[18px] mt-2 text-dm-text-2">{note}</p>

        <ol aria-label="Steps" className="-mx-2">
          {STEPS.map((step, index) => (
            <TimelineStep
              key={step.name}
              ref={(element) => { rowRefs.current[index] = element; }}
              name={step.name}
              note={step.note}
              unit={step.unit}
              inFilm={index === view.scene}
              state={stepState(index, moment)}
              result={resultOf(index)}
              onReplay={canReplay(index) ? () => playerRef.current?.jump(index) : null}
            />
          ))}
        </ol>

        <div className="mt-5 lg:mt-auto lg:pt-5">
          <button
            type="button"
            onClick={onOpenChat}
            disabled={!ready}
            className="min-h-12 w-full whitespace-nowrap rounded-xl bg-dm-text-1 px-3 font-bold text-dm-base transition-opacity hover:opacity-90 disabled:opacity-30"
          >
            Ask the first question
          </button>
        </div>
      </section>

      <FilmStage
        data={film.data}
        status={repo.status}
        openedLate={film.openedLate}
        learned={learned}
        copying={copying}
        playerRef={playerRef}
        onStep={writeStep}
        onView={setView}
        onBroken={setBroken}
      />
    </main>
  );
}
