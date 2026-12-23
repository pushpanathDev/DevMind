import { Download, RotateCcw } from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { isAgentLimit } from "@/lib/agentText";
import type { Turn } from "@/lib/chatMessages";
import type { SourceSelection } from "@/lib/sources";
import { Answer } from "./Answer";

interface Props {
  turn: Turn;
  isLatest: boolean;
  /** Set on the latest turn. */
  sectionRef?: React.Ref<HTMLElement>;
  /** At least as high as the chat, so that its question can be at the top. */
  fillsBox: boolean;
  /** Any answer is being written. */
  loading: boolean;
  waitSeconds: number;
  source: SourceSelection | null;
  onOpenSource: (source: SourceSelection, trigger: HTMLElement) => void;
  onRetry: () => void;
  onRetryQuick: () => void;
  onExport: () => void;
}

const QUIET_BUTTON =
  "inline-flex min-h-11 items-center gap-2 text-sm text-dm-text-2 transition-colors hover:text-dm-text-1";
const BORDER_BUTTON =
  "inline-flex min-h-11 items-center gap-2 rounded-xl border border-dm-control px-4 text-sm font-semibold transition-colors hover:bg-dm-elevated";

/** A question with its answer and the actions for both. */
export function TurnView(props: Props) {
  const { turn, isLatest, loading, waitSeconds } = props;
  const { question, answer } = turn;

  const finished = answer?.role === "assistant" && !!answer.content;
  const agentLimit = answer?.role === "error" && isAgentLimit(answer.content);
  const canRetry = isLatest && !loading && waitSeconds <= 0 && !agentLimit;

  return (
    <section ref={props.sectionRef} className={`flex flex-col gap-[22px] ${props.fillsBox ? "min-h-[100cqh]" : ""}`}>
      <h2 className="max-w-[82%] self-end whitespace-pre-wrap rounded-[18px] rounded-br-md bg-dm-bubble px-4 py-2.5 text-base leading-normal [overflow-wrap:anywhere]">
        {question.content}
      </h2>

      {answer ? (
        <Answer answer={answer} waitSeconds={waitSeconds} source={props.source} onOpenSource={props.onOpenSource} />
      ) : (
        <p className="text-dm-text-2">No answer was saved for this question.</p>
      )}

      {!answer?.streaming && (
        <div className="-mt-4 flex flex-wrap items-center gap-x-5">
          {isLatest && !loading && agentLimit && (
            <button type="button" onClick={props.onRetryQuick} className={BORDER_BUTTON}>Ask in Quick mode</button>
          )}
          {canRetry && !finished && (
            <button type="button" onClick={props.onRetry} className={BORDER_BUTTON}>
              <RotateCcw aria-hidden="true" className="h-4 w-4" />
              Try again
            </button>
          )}
          {finished && <CopyButton text={answer.content} label="Copy answer" />}
          <CopyButton text={question.content} label="Copy question" />
          {canRetry && finished && (
            <button type="button" onClick={props.onRetry} className={QUIET_BUTTON}>
              <RotateCcw aria-hidden="true" className="h-4 w-4" />
              Try again
            </button>
          )}
          {isLatest && !loading && (
            <button type="button" onClick={props.onExport} className={QUIET_BUTTON}>
              <Download aria-hidden="true" className="h-4 w-4" />
              Export chat
            </button>
          )}
        </div>
      )}
    </section>
  );
}
