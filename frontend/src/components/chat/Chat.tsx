"use client";

import { useMemo, useRef, useState } from "react";
import { CodeSide } from "@/components/workspace/CodeSide";
import { MainArea, SideArea, type TopBarProps } from "@/components/workspace/MainArea";
import { ResizeHandle } from "@/components/workspace/ResizeHandle";
import { SidePanel } from "@/components/workspace/SidePanel";
import { useChat } from "@/hooks/useChat";
import type { RepoFiles } from "@/hooks/useRepoFiles";
import { toTurns } from "@/lib/chatMessages";
import { type CodeLayout } from "@/lib/codeSplit";
import { downloadChat } from "@/lib/exportChat";
import { chooseSideView, firstSource, type SidePick, type SideView, type SourceSelection } from "@/lib/sources";
import type { ChatMessage, ConversationMode, ConversationOut, ConversationWithMessages, Repo } from "@/lib/types";
import { Composer, type ComposerHandle } from "./Composer";
import { Conversation } from "./Conversation";
import { StarterQuestions } from "./StarterQuestions";
import { buildFileTree } from "@/lib/fileTree";
import { chooseNames, starterTabs } from "@/lib/starterQuestions";
import { TurnView } from "./TurnView";

interface Props {
  repo: Repo;
  repoFiles: RepoFiles;
  topBar: TopBarProps;
  conversationId?: string;
  loadedConversation?: ConversationWithMessages;
  mode: ConversationMode;
  onModeChange: (mode: ConversationMode) => void;
  onConversationCreated: (conversation: ConversationOut) => void;
  onMessagesSaved: () => void;
  onNewChat: () => void;
  /** The right side has its own column. If not, it opens as a panel over the page. */
  wide: boolean;
  /** The size of that column, which the reader can change. */
  layout: CodeLayout;
}

/** The conversation on the left and the code on the right. */
export function Chat(props: Props) {
  const { repo, mode, wide, onModeChange } = props;
  const { messages, loading, rateLimitWaits, send, retry, stop } = useChat({
    repoId: repo.id,
    conversationId: props.conversationId,
    loadedConversation: props.loadedConversation,
    onConversationCreated: props.onConversationCreated,
    onMessagesSaved: props.onMessagesSaved,
  });
  const composerRef = useRef<ComposerHandle>(null);
  /** Questions asked in this visit. */
  const [asked, setAsked] = useState(0);
  /** What the reader opened on the right side since the last question. */
  const [pick, setPick] = useState<SidePick | null>(null);
  /** What the right side showed when the last question was asked. */
  const [before, setBefore] = useState<SideView>({ kind: "files" });

  const [starterTab, setStarterTab] = useState(0);
  const { files, status, mainParts } = props.repoFiles;
  const tabs = useMemo(() => {
    // No questions until both answers are in, so that they do not change under the reader's eyes.
    if (mainParts === null || status === "loading") return [];
    const { main } = buildFileTree(files);
    return starterTabs(chooseNames(files, main, mainParts));
  }, [files, status, mainParts]);
  const suggestions = useMemo(() => {
    const open = tabs[starterTab] ?? tabs[0];
    return open ? open.questions.map((question) => question.text) : undefined;
  }, [tabs, starterTab]);

  const turns = toTurns(messages);
  const isNew = turns.length === 0;
  const latestAnswer = turns[turns.length - 1]?.answer ?? null;
  const view = chooseSideView(latestAnswer, pick, before, wide);
  const source = view?.kind === "code" ? view.source : null;

  const openView = (next: SideView) => {
    setPick({ view: next, wide });
    if (wide && props.layout.hidden) props.layout.onHiddenChange(false);
  };

  /** The button gets the focus, so that a closed panel gives it back. */
  const openFrom = (next: SideView, trigger: HTMLElement) => {
    trigger.focus({ preventScroll: true });
    openView(next);
  };

  const openSource = (answer: ChatMessage, next: SourceSelection, trigger: HTMLElement) =>
    openFrom({ kind: "code", source: next, contexts: answer.contexts ?? [] }, trigger);

  const latestSource = latestAnswer && firstSource(latestAnswer);
  const openLatest = (button: HTMLElement) => {
    if (latestSource) openSource(latestAnswer, latestSource, button);
    else openFrom({ kind: "files" }, button);
  };

  const startAnswer = () => {
    if (view) setBefore(view);
    setPick(null);
    setAsked(asked + 1);
  };

  const ask = (question: string) => {
    startAnswer();
    send(question, mode);
  };

  const askAgain = (answerMode: ConversationMode) => {
    startAnswer();
    retry(turns[turns.length - 1].question.id, answerMode);
  };

  const askInQuickMode = () => {
    onModeChange("rag");
    askAgain("rag");
  };

  const askAboutFile = (path: string) => composerRef.current?.fill(`What does ${path} do?`);

  const sideProps = { repo, repoFiles: props.repoFiles, onViewChange: openView };

  return (
    <>
      <MainArea
        {...props.topBar}
        sideButton={wide ? undefined : { label: latestSource ? "Sources" : "Files", onClick: openLatest }}
      >
        {/* The question box keeps its place in this list, so it keeps the focus when it moves to the bottom. */}
        <div className={`min-h-0 flex-1 ${isNew ? "overflow-y-auto px-4 py-[26px] lg:px-7" : "flex flex-col"}`}>
          {isNew && (
            <h2 className="mb-3.5 break-words text-[21px] font-semibold leading-[1.3] tracking-[-0.012em]">
              What do you want to know about {repo.name}?
            </h2>
          )}
          {!isNew && (
            <Conversation
              turns={turns}
              asked={asked}
              renderTurn={(turn, isLatest) => (
                <TurnView
                  turn={turn}
                  city={props.repoFiles.city}
                  isLatest={isLatest}
                  loading={loading}
                  waitSeconds={turn.answer ? rateLimitWaits[turn.answer.id] ?? 0 : 0}
                  source={source && source.answerId === turn.answer?.id ? source : null}
                  onOpenSource={(next, trigger) => openSource(turn.answer!, next, trigger)}
                  onRetry={() => askAgain(mode)}
                  onRetryQuick={askInQuickMode}
                  onNewChat={props.onNewChat}
                  onExport={() => downloadChat(messages, repo.name)}
                />
              )}
            />
          )}
          <div className={isNew ? "" : "flex-shrink-0 px-3 pb-3 lg:px-5 lg:pb-[18px]"}>
            <Composer
              ref={composerRef}
              placeholder={isNew ? "Name a function, a file or a behaviour" : "Ask a follow-up"}
              suggestions={isNew ? suggestions : undefined}
              rows={isNew ? 2 : 1}
              mode={mode}
              loading={loading}
              onModeChange={onModeChange}
              onAsk={ask}
              onStop={stop}
            />
          </div>
          {isNew && <StarterQuestions tabs={tabs} tab={starterTab} onTabChange={setStarterTab} onAsk={ask} />}
        </div>
      </MainArea>

      {view && wide && (
        <>
          <SideArea layout={props.layout}>
            <CodeSide {...sideProps} view={view} onPickFile={askAboutFile} />
          </SideArea>
          {!props.layout.hidden && <ResizeHandle layout={props.layout} />}
        </>
      )}
      {view && !wide && (
        <SidePanel side="right" label="Code" onClosed={() => setPick(null)}>
          {(close) => (
            <div className="flex h-full bg-dm-panel">
              <CodeSide {...sideProps} view={view} onPickFile={(path) => close(() => askAboutFile(path))} onClose={() => close()} />
            </div>
          )}
        </SidePanel>
      )}
    </>
  );
}
