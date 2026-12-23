import { alignCode, type Scene } from "@/lib/searchScenes";
import { fileName, sourceFiles } from "@/lib/sources";
import type { AgentStep, ChatMessage, PreviewLine } from "@/lib/types";

/** The stage is 218px high with 14px of space above and below. It has room for 6 files or 3 calls. */
const MAX_FILES = 6;
const MAX_CALLS = 3;
const FILE_COLUMNS = 3;
const BAR_WIDTHS = [75, 56, 89, 41, 67, 82, 48];
const BARS = [0, 1, 2, 3, 4];
const BEAM_MS = 900;

/** Small file cards. The beam passes once over named files and keeps coming back while there are none. */
function FileCards({ files, all }: { files: string[]; all: boolean }) {
  const cards: (string | null)[] = files.slice(0, all ? files.length : MAX_FILES);
  // The stage is always full: cards without a name are the files that do not match.
  while (!all && cards.length < MAX_FILES) cards.push(null);
  const rows = MAX_FILES / FILE_COLUMNS;

  return (
    <>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {cards.map((file, index) => {
          const row = Math.floor(index / FILE_COLUMNS);
          return (
            <div
              key={index}
              className={`flex h-[88px] min-w-0 flex-col justify-between rounded-[10px] bg-dm-elevated px-3 pb-3 pt-2 ${
                all ? "" : "max-sm:[&:nth-child(n+5)]:hidden"
              }`}
            >
              <p className="h-4 flex-shrink-0 truncate font-mono text-xs leading-4">
                {file && <span title={file} className="animate-appear">{fileName(file)}</span>}
              </p>
              {BARS.map((bar) => (
                <div
                  key={bar}
                  style={{ width: `${BAR_WIDTHS[(index * 2 + bar) % BAR_WIDTHS.length]}%` }}
                  className="h-[5px] rounded-full bg-dm-raised"
                >
                  {/* One line was found per file. It lights up when the beam gets there. */}
                  {file && bar === (index * 2 + 1) % BARS.length && (
                    <div
                      style={{ animationDelay: `${Math.round((BEAM_MS * (row + (bar + 1) / BARS.length)) / rows)}ms` }}
                      className="h-full animate-appear rounded-full bg-dm-accent"
                    />
                  )}
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <div className={`absolute inset-0 opacity-0 ${files.length > 0 ? "animate-beam" : "animate-beam-loop"}`}>
        <div className="absolute inset-x-0 bottom-0 h-10 border-b border-dm-accent/50 bg-beam" />
      </div>
    </>
  );
}

/** Numbered code. It scrolls in as a whole, or its lines appear one after another. */
function CodeLines({ preview, oneByOne }: { preview: PreviewLine[]; oneByOne: boolean }) {
  const texts = alignCode(preview);
  return (
    <div className={`w-max min-w-full font-mono text-[13.5px] leading-[26px] ${oneByOne ? "" : "animate-code-in"}`}>
      {preview.map((line, index) => {
        const delay = { animationDelay: `${index * 110}ms` };
        return (
          <div key={index} style={oneByOne ? delay : undefined} className={`relative flex h-[26px] gap-[18px] pr-3 ${oneByOne ? "animate-appear" : ""}`}>
            {!oneByOne && index === 0 && (
              <span style={{ animationDelay: "600ms" }} className="absolute inset-0 animate-appear rounded bg-dm-accent/[.15]" />
            )}
            {oneByOne && <span style={delay} className="absolute inset-0 animate-read-light rounded bg-dm-accent/[.15] opacity-0" />}
            <span className="relative w-[42px] flex-shrink-0 text-right text-dm-text-3">{line.line}</span>
            <span className="relative whitespace-pre">{texts[index]}</span>
          </div>
        );
      })}
    </div>
  );
}

const CALL_CARD = "flex min-w-0 flex-col justify-center rounded-[10px] px-3 sm:px-4 font-mono";

/** The function and some of its callers (on its left) or of the functions it calls (on its right). */
function CallMap({ step, preview, all }: { step: AgentStep; preview: PreviewLine[]; all: boolean }) {
  const callers = step.action === "callers_of";
  const calls = all ? preview : preview.slice(0, MAX_CALLS);
  const crowded = calls.length > 2;
  const cardHeight = crowded ? 50 : 60;
  const gap = crowded ? 8 : 25;
  const height = calls.length * cardHeight + (calls.length - 1) * gap;
  const middle = height / 2;

  return (
    <div className="flex h-full items-center">
      <div className={`relative flex min-w-0 flex-[45_45_0%] flex-col ${callers ? "" : "order-3"}`} style={{ gap }}>
        {calls.map((call, index) => (
          <div key={index} title={call.text || undefined} style={{ height: cardHeight }} className={`${CALL_CARD} bg-dm-elevated`}>
            <span className="truncate text-sm leading-5">{call.text || fileName(call.file)}</span>
            <span className="truncate text-xs leading-4 text-dm-text-2">{fileName(call.file)}{call.line ? `:${call.line}` : ""}</span>
          </div>
        ))}
        {preview.length > calls.length && (
          <span className="absolute left-0 top-full pl-3 text-xs leading-5 text-dm-text-3 sm:pl-4">+{preview.length - calls.length} more</span>
        )}
      </div>
      <svg aria-hidden="true" viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" fill="none" style={{ height }} className="order-2 min-w-0 flex-[12_12_0%] animate-draw stroke-dm-accent">
        {calls.map((_, index) => {
          const y = index * (cardHeight + gap) + cardHeight / 2;
          const [from, to] = callers ? [y, middle] : [middle, y];
          return <path key={index} d={`M0 ${from}H50V${to}H100`} strokeWidth="2" vectorEffect="non-scaling-stroke" />;
        })}
      </svg>
      <div className={`h-[60px] flex-[43_43_0%] bg-dm-accent/[.12] text-dm-accent ${CALL_CARD} ${callers ? "order-3" : ""}`}>
        <span title={step.detail} className="truncate text-sm leading-5">{step.detail}</span>
        {/* The calls of a function are in its own file. Where a called function is defined is not known here. */}
        {!callers && <span className="truncate text-xs leading-4 text-dm-text-2">{fileName(preview[0].file)}</span>}
      </div>
    </div>
  );
}

/** The files, callers or code lines of a step. all shows them without the limits of the stage. */
function Picture({ step, all }: { step: AgentStep; all: boolean }) {
  const preview = step.preview ?? [];
  switch (step.action) {
    case "search":
      return <FileCards files={preview.map((line) => line.file)} all={all} />;
    case "callers_of":
    case "callees_of":
      return <CallMap step={step} preview={preview} all={all} />;
    default:
      return <CodeLines preview={preview} oneByOne={step.action === "read_lines"} />;
  }
}

/** A picture of one step, or of the search before the first step. The title row says the same in words. */
export function SearchStage({ answer, scene }: { answer: ChatMessage; scene: Scene }) {
  const steps = answer.agent_steps ?? [];
  const step = scene.stage >= 0 ? steps[scene.stage] : null;
  // The sources are drawn only when no steps led to them.
  const sources = steps.length === 0 ? sourceFiles(answer.contexts ?? []) : [];
  return (
    <div aria-hidden="true" className="relative h-[218px] overflow-hidden px-4 py-3.5 max-sm:px-3">
      {step ? <Picture key={step.number} step={step} all={false} /> : <FileCards files={sources} all={false} />}
    </div>
  );
}

/** Everything a finished step has found. Without motion, every part of a picture rests in its final place. */
export function StepPicture({ step }: { step: AgentStep }) {
  return (
    <div className="relative overflow-x-auto border-t border-dm-border px-4 py-3.5 max-sm:px-3 [&_*]:!animate-none">
      <Picture step={step} all />
    </div>
  );
}
