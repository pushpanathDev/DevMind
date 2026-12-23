import type { IndexCounts } from "@/hooks/useRepoStatus";
import type { Repo } from "@/lib/types";

/** Same order as the step index from useRepoStatus. */
const STEPS = [
  { name: "Clone", detail: "Copy the latest version of the code" },
  { name: "Parse", detail: "Find every function and class" },
  { name: "Chunk", detail: "Split files at functions and classes" },
  { name: "Embed", detail: "Turn each chunk into something searchable by meaning" },
  { name: "Index", detail: "Save it all and record which function calls which" },
];

function Count({ label, value }: { label: string; value: number | null }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-[15px] text-dm-text-2">{label}</dt>
      <dd className="text-[40px] font-semibold tabular-nums leading-[1.1] tracking-[-0.03em]">
        {value === null ? "–" : value.toLocaleString()}
      </dd>
    </div>
  );
}

type StepState = "Done" | "Working" | "Waiting" | "–";

function StepRow({ name, detail, state }: { name: string; detail: string; state: StepState }) {
  const working = state === "Working";
  const reached = working || state === "Done";
  const stateColor = working ? "text-dm-accent" : reached ? "text-dm-text-1" : "text-dm-text-3";

  return (
    <li
      aria-current={working ? "step" : undefined}
      className="relative flex flex-wrap items-baseline gap-x-7 gap-y-0.5 overflow-hidden border-t border-[#22272d] px-[18px] py-[17px]"
    >
      {working && <span aria-hidden="true" className="absolute inset-0 animate-sweep bg-sweep" />}
      <span className={`relative flex-1 text-[22px] font-semibold tracking-[-0.02em] sm:flex-[0_1_190px] ${reached ? "" : "text-dm-text-2"}`}>
        {name}
      </span>
      {/* On phones the state stays next to the name and the detail goes below. */}
      <span className={`relative order-last basis-full sm:order-none sm:flex-[1_1_300px] ${reached ? "text-dm-code" : "text-dm-text-3"}`}>
        {detail}
      </span>
      <span className={`relative ml-auto min-w-[92px] text-right font-semibold ${stateColor}`}>{state}</span>
    </li>
  );
}

interface Props {
  repo: Repo;
  /** Null while the current step is not known. */
  activeStep: number | null;
  counts: IndexCounts;
  onOpenChat: () => void;
}

/** A repo that is queued, being read, or just finished. */
export function IndexingScreen({ repo, activeStep, counts, onOpenChat }: Props) {
  const ready = repo.status === "ready";
  const pending = repo.status === "pending";

  let headline = `Reading ${repo.name}`;
  let note = "Small repos are quick. A repo the size of Flask takes about 3 minutes.";
  if (ready) {
    headline = `${repo.name} is ready`;
    note = "Everything is indexed. Your questions now search this copy of the repo.";
  } else if (pending) {
    headline = `${repo.name} is in the queue`;
    note = "Reading starts shortly.";
  } else if (activeStep === null) {
    note = "Reading is under way. The steps show here as soon as the next one starts.";
  }

  const stepState = (index: number): StepState => {
    if (ready) return "Done";
    if (pending) return "Waiting";
    if (activeStep === null) return "–";
    if (index < activeStep) return "Done";
    return index === activeStep ? "Working" : "Waiting";
  };

  return (
    <main className="flex flex-1 flex-col justify-between gap-11 px-page pb-11 pt-[clamp(24px,4vw,60px)]">
      <div className="flex flex-wrap items-end justify-between gap-x-12 gap-y-6">
        <h1
          aria-live="polite"
          className="min-w-0 flex-[1_1_480px] break-words text-[clamp(40px,5.8vw,84px)] font-bold leading-[.98] tracking-[-0.045em]"
        >
          {headline}
        </h1>
        {/* The last event can be missed, so a finished repo shows its saved totals. */}
        <dl className="flex flex-wrap gap-x-10 gap-y-3.5">
          <Count label="files" value={ready ? repo.file_count : counts.files} />
          <Count label="code chunks" value={ready ? repo.chunk_count : counts.chunks} />
          <Count label="call links" value={ready ? repo.edge_count ?? null : counts.callLinks} />
        </dl>
      </div>

      <ol aria-label="Steps" className="flex flex-col">
        {STEPS.map((step, index) => (
          <StepRow key={step.name} name={step.name} detail={step.detail} state={stepState(index)} />
        ))}
      </ol>

      <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-6 gap-y-3.5">
        <p className="max-w-[40em] text-dm-text-2">{note}</p>
        {ready && (
          <button
            type="button"
            onClick={onOpenChat}
            className="min-h-12 animate-fade-in rounded-xl bg-dm-accent px-[22px] font-bold text-dm-base transition-opacity hover:opacity-90"
          >
            Ask the first question
          </button>
        )}
      </div>
    </main>
  );
}
