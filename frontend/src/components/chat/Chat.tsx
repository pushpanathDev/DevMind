"use client";

import { ArrowDown } from "lucide-react";
import { CodePanel } from "@/components/workspace/CodePanel";
import { MainArea, type TopBarProps } from "@/components/workspace/MainArea";
import { SidePanel } from "@/components/workspace/SidePanel";
import { useChat } from "@/hooks/useChat";
import { useCodePanel } from "@/hooks/useCodePanel";
import { useQuestionScroll } from "@/hooks/useQuestionScroll";
import { toTurns } from "@/lib/chatMessages";
import { downloadChat } from "@/lib/exportChat";
import type { SourceSelection } from "@/lib/sources";
import type { ConversationMode, ConversationOut, ConversationWithMessages, Repo } from "@/lib/types";
import { Composer } from "./Composer";
import { EmptyChat } from "./EmptyChat";
import { TurnView } from "./TurnView";

interface Props {
  repo: Repo;
  topBar: TopBarProps;
  conversationId?: string;
  loadedConversation?: ConversationWithMessages;
  mode: ConversationMode;
  onModeChange: (mode: ConversationMode) => void;
  onConversationCreated: (conversation: ConversationOut) => void;
  onMessagesSaved: () => void;
  /** The code has its own column. */
  wide: boolean;
  /** The source whose code is open, or null. */
  source: SourceSelection | null;
  onSourceChange: (source: SourceSelection | null) => void;
}

/** Messages and composer share one column. The gutters keep both in line next to a scrollbar. */
const AREA_CLASS = "relative px-4 [scrollbar-gutter:stable_both-edges]";
const COLUMN_CLASS = "mx-auto w-full max-w-[772px]";

/** The chat and, next to it or over it, the code of one source. */
export function Chat(props: Props) {
  const { repo, mode, wide, source, onModeChange, onSourceChange } = props;
  const { messages, loading, rateLimitWaits, send, retry, stop } = useChat({
    repoId: repo.id,
    conversationId: props.conversationId,
    loadedConversation: props.loadedConversation,
    onConversationCreated: props.onConversationCreated,
    onMessagesSaved: props.onMessagesSaved,
  });
  const { boxRef, latestRef, fillsBox, atBottom, checkBottom, jumpToLatest, showQuestion } = useQuestionScroll();
  const { openCode, closeCode } = useCodePanel({ boxRef, wide, source, onSourceChange });

  const turns = toTurns(messages);
  const latestAnswer = turns[turns.length - 1]?.answer;
  const contexts = messages.find((msg) => msg.id === source?.answerId)?.contexts ?? [];

  const ask = (question: string) => {
    onSourceChange(null);
    showQuestion();
    send(question, mode);
  };

  const askAgain = (answerMode: ConversationMode) => {
    onSourceChange(null);
    showQuestion();
    retry(turns[turns.length - 1].question.id, answerMode);
  };

  const askInQuickMode = () => {
    onModeChange("rag");
    askAgain("rag");
  };

  const renderCode = (onClose: () => void) => source && (
    <CodePanel
      repo={repo}
      contexts={contexts}
      source={source}
      onMove={(index) => onSourceChange({ ...source, index, lines: null })}
      onClose={onClose}
    />
  );

  return (
    <>
      <MainArea
        {...props.topBar}
        onOpenSources={latestAnswer?.contexts?.length
          ? (button) => openCode({ answerId: latestAnswer.id, index: 0, lines: null }, button)
          : undefined}
      >
        <div className="relative min-h-0 flex-1">
          <div ref={boxRef} onScroll={checkBottom} className={`h-full [container-type:size] overflow-y-auto pb-6 pt-7 ${AREA_CLASS}`}>
            <div className={`flex flex-col gap-10 ${COLUMN_CLASS}`}>
              {turns.length === 0 && <EmptyChat repoName={repo.name} onAsk={ask} />}
              {turns.map((turn, index) => (
                <TurnView
                  key={turn.question.id}
                  turn={turn}
                  isLatest={index === turns.length - 1}
                  sectionRef={index === turns.length - 1 ? latestRef : undefined}
                  fillsBox={fillsBox && index === turns.length - 1}
                  loading={loading}
                  waitSeconds={turn.answer ? rateLimitWaits[turn.answer.id] ?? 0 : 0}
                  source={source?.answerId === turn.answer?.id ? source : null}
                  onOpenSource={openCode}
                  onRetry={() => askAgain(mode)}
                  onRetryQuick={askInQuickMode}
                  onExport={() => downloadChat(messages, repo.name)}
                />
              ))}
            </div>
          </div>
          {!atBottom && (
            <button
              type="button"
              onClick={jumpToLatest}
              aria-label="Jump to latest"
              title="Jump to latest"
              className="absolute bottom-3 left-1/2 -ml-[18px] flex h-9 w-9 animate-fade-in items-center justify-center rounded-full border border-dm-control bg-dm-surface shadow-modal transition-colors hover:bg-dm-elevated"
            >
              <ArrowDown aria-hidden="true" className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className={`flex-shrink-0 overflow-y-hidden pb-3 lg:pb-5 ${AREA_CLASS}`}>
          <div className={COLUMN_CLASS}>
            <Composer
              placeholder={turns.length === 0 ? `Ask about ${repo.name}` : `Ask a follow-up about ${repo.name}`}
              mode={mode}
              loading={loading}
              onModeChange={onModeChange}
              onAsk={ask}
              onStop={stop}
            />
          </div>
        </div>
      </MainArea>

      {contexts.length > 0 && wide && (
        <section aria-label="Code" className="flex min-w-0 flex-[51_51_0%] animate-from-right overflow-hidden rounded-2xl border border-dm-border">
          {renderCode(closeCode)}
        </section>
      )}
      {contexts.length > 0 && !wide && (
        <SidePanel side="right" label="Code" onClosed={closeCode}>
          {(close) => renderCode(() => close())}
        </SidePanel>
      )}
    </>
  );
}
