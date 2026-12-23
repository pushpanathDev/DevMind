import { alignCode } from "@/lib/searchScenes";
import { fileName } from "@/lib/sources";
import type { AgentStep, PreviewLine } from "@/lib/types";

/** The stage is 222px high: 20px of space above and below 182px of content. */
const MAX_FILES = 6;
const BAR_WIDTHS = [75, 56, 89, 41, 67, 82, 48];
const BARS = [0, 1, 2, 3, 4];

/** Small file cards. The beam passes once over named files and keeps coming back while there are none. */
function FileCards({ files, keepEmpty }: { files: string[]; keepEmpty: boolean }) {
  const cards: (string | null)[] = files.slice(0, MAX_FILES);
  while (keepEmpty && cards.length < MAX_FILES) cards.push(null);

  return (
    <>
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
        {cards.map((file, index) => {
          const row = Math.floor(index / 3);
          return (
            <div key={index} className="h-[86px] min-w-0 rounded-[10px] bg-dm-elevated px-3 pt-2 max-sm:[&:nth-child(n+5)]:hidden">
              <p className="h-4 truncate font-mono text-xs leading-4">
                {file && <span className="animate-appear">{fileName(file)}</span>}
              </p>
              {BARS.map((bar) => (
                <div
                  key={bar}
                  style={{ width: `${BAR_WIDTHS[(index * 2 + bar) % BAR_WIDTHS.length]}%` }}
                  className="mt-1.5 h-[5px] rounded-full bg-dm-border-strong"
                >
                  {/* One line was found per file. It lights up when the beam gets there. */}
                  {file && bar === (index * 2 + 1) % BARS.length && (
                    <div style={{ animationDelay: `${200 + row * 380 + bar * 45}ms` }} className="h-full animate-appear rounded-full bg-dm-accent" />
                  )}
                </div>
              ))}
            </div>
          );
        })}
      </div>
      <div className={`absolute inset-x-0 top-0 h-10 border-b border-dm-accent/50 bg-beam opacity-0 ${files.length > 0 ? "animate-beam" : "animate-beam-loop"}`} />
    </>
  );
}

/** Numbered code. It scrolls in as a whole, or its lines appear one after another. */
function CodeLines({ preview, oneByOne }: { preview: PreviewLine[]; oneByOne: boolean }) {
  const texts = alignCode(preview);
  return (
    <div className={`font-mono text-[13.5px] leading-[26px] ${oneByOne ? "" : "animate-code-in"}`}>
      {preview.map((line, index) => {
        const delay = { animationDelay: `${index * 110}ms` };
        return (
          <div key={index} style={oneByOne ? delay : undefined} className={`relative flex h-[26px] gap-[18px] ${oneByOne ? "animate-appear" : ""}`}>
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

const MAX_CALLS = 3;
const CALL_CARD = "flex min-w-0 flex-col justify-center rounded-[10px] px-3 sm:px-4 font-mono";

/** The function and up to 3 of its callers (on its left) or of the functions it calls (on its right). */
function CallMap({ step, preview }: { step: AgentStep; preview: PreviewLine[] }) {
  const callers = step.action === "callers_of";
  const calls = preview.slice(0, MAX_CALLS);
  const cardHeight = calls.length === MAX_CALLS ? 50 : 60;
  const gap = calls.length === MAX_CALLS ? 8 : 25;
  const height = calls.length * cardHeight + (calls.length - 1) * gap;
  const middle = height / 2;

  return (
    <div className="flex h-full items-center">
      <div className={`relative flex min-w-0 flex-[45_45_0%] flex-col ${callers ? "" : "order-3"}`} style={{ gap }}>
        {calls.map((call, index) => (
          <div key={index} style={{ height: cardHeight }} className={`${CALL_CARD} bg-dm-elevated`}>
            <span className="truncate text-sm leading-5">{call.text || fileName(call.file)}</span>
            <span className="truncate text-xs leading-4 text-dm-text-2">{fileName(call.file)}{call.line ? `:${call.line}` : ""}</span>
          </div>
        ))}
        {preview.length > MAX_CALLS && (
          <span className="absolute left-0 top-full pl-3 text-xs leading-5 text-dm-text-3 sm:pl-4">+{preview.length - MAX_CALLS} more</span>
        )}
      </div>
      <svg viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" fill="none" style={{ height }} className="min-w-0 flex-[15_15_0%] animate-draw stroke-dm-accent order-2">
        {calls.map((_, index) => {
          const y = index * (cardHeight + gap) + cardHeight / 2;
          const [from, to] = callers ? [y, middle] : [middle, y];
          return <path key={index} d={`M0 ${from}H50V${to}H100`} strokeWidth="2" vectorEffect="non-scaling-stroke" />;
        })}
      </svg>
      <div className={`h-[60px] flex-[40_40_0%] bg-dm-accent/[.12] text-dm-accent ${CALL_CARD} ${callers ? "order-3" : ""}`}>
        <span className="truncate text-sm leading-5">{step.detail}</span>
        {/* The calls of a function are in its own file. Where a called function is defined is not known here. */}
        {!callers && <span className="truncate text-xs leading-4 text-dm-text-2">{fileName(preview[0].file)}</span>}
      </div>
    </div>
  );
}

function Picture({ step, sources }: { step: AgentStep | null; sources: string[] }) {
  const preview = step?.preview ?? [];
  if (!step) return <FileCards files={sources} keepEmpty />;
  switch (step.action) {
    case "search":
      return <FileCards files={preview.map((line) => line.file)} keepEmpty={false} />;
    case "callers_of":
    case "callees_of":
      return <CallMap step={step} preview={preview} />;
    default:
      return <CodeLines preview={preview} oneByOne={step.action === "read_lines"} />;
  }
}

/** A picture of one step, or of the search before the first step. The title row says the same in words. */
export function SearchStage({ step, sources }: { step: AgentStep | null; sources: string[] }) {
  return (
    <div aria-hidden="true" className="relative h-[222px] overflow-hidden rounded-2xl bg-dm-base/80 p-5 max-sm:px-3">
      <Picture key={step?.number ?? 0} step={step} sources={sources} />
    </div>
  );
}
