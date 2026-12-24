import { useRef } from "react";
import { ChevronDown } from "lucide-react";
import { fallbackText } from "@/lib/agentText";
import { findSource, parseCitation, type SourceSelection } from "@/lib/sources";
import type { ChatMessage, CityFile } from "@/lib/types";
import { AnswerText } from "./AnswerText";
import { CitationChip } from "./CitationChip";
import { LiveSearch } from "./LiveSearch";

interface Props {
  answer: ChatMessage;
  /** The files of the repo as buildings, for the animation of the search. */
  city: CityFile[] | null;
  /** Seconds left before a retry is allowed, after a rate limit. */
  waitSeconds: number;
  /** The source whose code is open, when it belongs to this answer. */
  source: SourceSelection | null;
  onOpenSource: (source: SourceSelection, trigger: HTMLElement) => void;
}

function RewrittenQuestion({ question }: { question: string }) {
  return (
    <details className="group max-w-line text-sm text-dm-text-2">
      <summary className="inline-flex min-h-11 cursor-pointer list-none items-center gap-2 transition-colors hover:text-dm-text-1 [&::-webkit-details-marker]:hidden">
        Question rewritten from chat history
        <ChevronDown aria-hidden="true" className="h-4 w-4 transition-transform group-open:rotate-180" />
      </summary>
      <p className="break-words pb-2 text-[15px] text-dm-text-1">{question}</p>
    </details>
  );
}

function waitText(seconds: number): string {
  if (seconds <= 0) return "The free answer service was busy. You can try again now.";
  const wait = seconds <= 90 ? `${seconds} s` : `${Math.ceil(seconds / 60)} min`;
  return `The free answer service is busy. You can try again in ${wait}.`;
}

export function Answer({ answer, city, waitSeconds, source, onOpenSource }: Props) {
  /** The small stack of cards in the line about the search. */
  const stackRef = useRef<SVGSVGElement>(null);
  const contexts = answer.contexts ?? [];
  const fallback = answer.agent_result ? fallbackText(answer.agent_result) : null;
  const rewritten = answer.rewritten_queries ?? [];

  const renderCitation = (raw: string) => {
    const citation = parseCitation(raw);
    if (!citation) return `[${raw}]`;
    const index = findSource(contexts, citation);
    const lines = citation.lines;
    // A source opened without a citation marks every citation of it.
    const open = source !== null && source.index === index
      && (source.lines === null || (source.lines.start === lines.start && source.lines.end === lines.end));
    return (
      <CitationChip
        citation={citation}
        open={open}
        onOpen={index < 0 ? undefined : (trigger) => onOpenSource({ answerId: answer.id, index, lines }, trigger)}
      />
    );
  };

  return (
    <>
      {/* An answer that is asked again keeps its id, but gets a new time. */}
      <LiveSearch key={answer.timestamp.getTime()} answer={answer} city={city} stackRef={stackRef} />
      {fallback && <p className="-mt-2 max-w-line text-[13.5px] text-dm-text-2">{fallback}</p>}
      {answer.role === "error" && <p role="alert" className="max-w-line break-words text-red-400">{answer.content}</p>}
      {answer.role === "rate_limit" && <p className="text-dm-text-2">{waitText(waitSeconds)}</p>}
      {answer.role === "assistant" && answer.content && (
        <AnswerText
          text={answer.content}
          renderCitation={renderCitation}
          live={!!answer.streaming && !answer.replaced}
          stackRef={stackRef}
        />
      )}
      {answer.interrupted && (
        <p className="text-dm-text-2">
          {answer.content ? "This answer stopped before the end." : "Stopped before any text arrived."}
        </p>
      )}
      {!answer.streaming && rewritten.length > 0 && <RewrittenQuestion question={rewritten[0]} />}
    </>
  );
}
