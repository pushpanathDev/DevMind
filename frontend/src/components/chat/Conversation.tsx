"use client";

import { Fragment } from "react";
import { ArrowDown } from "lucide-react";
import { useQuestionScroll } from "@/hooks/useQuestionScroll";
import type { Turn } from "@/lib/chatMessages";

interface Props {
  turns: Turn[];
  /** Questions asked in this visit. From the first one on, the latest turn is as high as the box. */
  asked: number;
  renderTurn: (turn: Turn, isLatest: boolean) => React.ReactNode;
}

/** The scrolling questions and answers. */
export function Conversation({ turns, asked, renderTurn }: Props) {
  const { boxRef, latestRef, atBottom, checkBottom, jumpToLatest } = useQuestionScroll(asked);

  return (
    <div className="relative min-h-0 flex-1">
      <div
        ref={boxRef}
        data-conversation=""
        onScroll={checkBottom}
        className="h-full overflow-y-auto px-4 pb-[30px] pt-[26px] text-[15.5px] leading-[1.62] [container-type:size] lg:px-7"
      >
        <div className="flex flex-col gap-7">
          {turns.map((turn, index) => {
            const isLatest = index === turns.length - 1;
            return (
              <Fragment key={turn.question.id}>
                {index > 0 && <hr className="border-dm-border" />}
                <section
                  ref={isLatest ? latestRef : undefined}
                  className={`flex flex-col gap-[18px] ${isLatest && asked > 0 ? "min-h-[100cqh]" : ""}`}
                >
                  {renderTurn(turn, isLatest)}
                </section>
              </Fragment>
            );
          })}
        </div>
      </div>
      {!atBottom && (
        <button
          type="button"
          onClick={jumpToLatest}
          aria-label="Jump to latest"
          title="Jump to latest"
          className="absolute bottom-3 right-5 flex h-9 w-9 animate-fade-in items-center justify-center rounded-full border border-dm-control bg-dm-surface shadow-modal transition-colors hover:bg-dm-elevated"
        >
          <ArrowDown aria-hidden="true" className="h-4 w-4" />
        </button>
      )}
    </div>
  );
}
