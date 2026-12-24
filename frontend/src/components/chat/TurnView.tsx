import { RotateCcw } from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { isAgentLimit } from "@/lib/agentText";
import type { Turn } from "@/lib/chatMessages";
import type { SourceSelection } from "@/lib/sources";
import type { CityFile } from "@/lib/types";
import { Answer } from "./Answer";
import { SourcesLine } from "./SourcesLine";

interface Props {
  turn: Turn;
  city: CityFile[] | null;
  isLatest: boolean;
  /** Any answer is being written. */
  loading: boolean;
  waitSeconds: number;
  source: SourceSelection | null;
  onOpenSource: (source: SourceSelection, trigger: HTMLElement) => void;
  onRetry: () => void;
  onRetryQuick: () => void;
  onNewChat: () => void;
  onExport: () => void;
}

const QUIET_BUTTON = "min-h-11 transition-colors hover:text-dm-text-1 lg:min-h-8";
const BORDER_BUTTON =
  "inline-flex min-h-11 items-center gap-2 rounded-[9px] border border-dm-control px-4 text-sm font-semibold text-dm-text-1 transition-colors hover:bg-dm-elevated lg:min-h-9";

/** A question with its answer and the actions for both. */
export function TurnView(props: Props) {
  const { turn, isLatest, loading, waitSeconds, source, onOpenSource } = props;
  const { question, answer } = turn;

  const finished = answer?.role === "assistant" && !!answer.content;
  const agentLimit = answer?.role === "error" && isAgentLimit(answer.content);
  const canRetry = isLatest && !loading && waitSeconds <= 0 && !agentLimit;

  return (
    <>
      <h2 className="max-w-line whitespace-pre-wrap text-pretty text-[19px] font-semibold leading-[1.38] tracking-[-0.01em] [overflow-wrap:anywhere]">
        {question.content}
      </h2>

      {answer ? (
        <Answer answer={answer} city={props.city} waitSeconds={waitSeconds} source={source} onOpenSource={onOpenSource} />
      ) : (
        <p className="text-dm-text-2">No answer was saved for this question.</p>
      )}

      {!answer?.streaming && (
        <div className="-mt-1.5 flex flex-wrap items-center gap-x-4 text-[13.5px] text-dm-text-3">
          {isLatest && !loading && agentLimit && (
            <button type="button" onClick={props.onRetryQuick} className={BORDER_BUTTON}>Ask in Quick mode</button>
          )}
          {canRetry && !finished && (
            <button type="button" onClick={props.onRetry} className={BORDER_BUTTON}>
              <RotateCcw aria-hidden="true" className="h-4 w-4" />
              Try again
            </button>
          )}
          {answer && finished && <SourcesLine answer={answer} source={source} onOpenSource={onOpenSource} />}
          <CopyButton text={finished ? answer.content : question.content} label={finished ? "Copy" : "Copy question"} />
          {canRetry && finished && (
            <button type="button" onClick={props.onRetry} className={QUIET_BUTTON}>Ask again</button>
          )}
          {isLatest && !loading && (
            <>
              <button type="button" onClick={props.onNewChat} className={QUIET_BUTTON}>New chat</button>
              <button type="button" onClick={props.onExport} className={QUIET_BUTTON}>Export chat</button>
            </>
          )}
        </div>
      )}
    </>
  );
}
