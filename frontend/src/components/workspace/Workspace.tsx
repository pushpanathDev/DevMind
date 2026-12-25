"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Chat } from "@/components/chat/Chat";
import { CommandPalette } from "@/components/CommandPalette";
import { DeleteRepoDialog } from "@/components/DeleteRepoDialog";
import { useCodeSplit } from "@/hooks/useCodeSplit";
import { useConversations } from "@/hooks/useConversations";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import { useRepoFiles } from "@/hooks/useRepoFiles";
import { useRepos } from "@/hooks/useRepos";
import { useWideScreen } from "@/hooks/useWideScreen";
import { getSavedMode, saveMode } from "@/lib/answerMode";
import { ApiError } from "@/lib/api";
import { type CodeLayout, DEFAULT_SHARE } from "@/lib/codeSplit";
import { getCodeHidden, getCodeShare, saveCodeHidden, saveCodeShare } from "@/lib/savedChoices";
import type { ConversationMode, Repo } from "@/lib/types";
import { repoSlug } from "@/lib/utils";
import { CodeBars } from "./CodeBars";
import { MainArea, SideArea, type TopBarProps } from "./MainArea";
import { Rail, type RailProps } from "./Rail";
import { SidePanel } from "./SidePanel";

interface Props {
  repo: Repo;
  onReindex: () => Promise<void>;
  onDelete: () => Promise<void>;
}

/** The page of a ready repo: the rail, the conversation and the code. */
export function Workspace({ repo, onReindex, onDelete }: Props) {
  const router = useRouter();
  const { repos } = useRepos();
  const repoFiles = useRepoFiles(repo.id);
  const chats = useConversations(repo.id);
  const [mode, setMode] = useState<ConversationMode>(getSavedMode);
  const wide = useWideScreen();
  const [codeHidden, setCodeHidden] = useState(getCodeHidden);
  const [codeBigger, setCodeBigger] = useState(false);
  const [codeShare, setCodeShare] = useState(() => getCodeShare() ?? DEFAULT_SHARE);
  const splitRef = useCodeSplit(codeShare, codeBigger, codeHidden);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  /** A line above the chat, such as an action that failed. A failed re-index leaves the old index in use. */
  const [notice, setNotice] = useState<string | null>(repo.error || null);

  useKeyboardShortcuts({ onCommandPalette: () => setPaletteOpen(true) });

  const changeMode = (next: ConversationMode) => {
    setMode(next);
    saveMode(next);
  };

  const changeCodeHidden = (next: boolean) => {
    setCodeHidden(next);
    setCodeBigger(false);
    saveCodeHidden(next);
  };

  /** A drag, a key or a double-click ends the bigger state. */
  const changeCodeShare = (next: number) => {
    setCodeShare(next);
    setCodeBigger(false);
    saveCodeShare(next);
  };

  const codeLayout: CodeLayout = {
    hidden: codeHidden,
    bigger: codeBigger,
    share: codeShare,
    onHiddenChange: changeCodeHidden,
    onBiggerChange: setCodeBigger,
    onShareChange: changeCodeShare,
    onShareReset: () => changeCodeShare(DEFAULT_SHARE),
  };

  const handleReindex = async () => {
    setNotice(`Starting to re-index ${repo.name}…`);
    try {
      await onReindex();
    } catch (err) {
      setNotice(err instanceof ApiError ? err.message : "Could not reach the server. Please try again.");
    }
  };

  const handleDelete = async () => {
    setConfirmingDelete(false);
    setNotice(`Deleting ${repo.name}…`);
    try {
      await onDelete();
      router.push("/");
    } catch {
      setNotice(`Could not delete ${repo.name}. Please try again.`);
    }
  };

  const railProps: RailProps = {
    repo,
    repos,
    chats,
    onReindex: handleReindex,
    onDeleteRepo: () => setConfirmingDelete(true),
    onProblem: setNotice,
  };
  const openDrawer = () => setDrawerOpen(true);
  const openChat = chats.conversations.find((chat) => chat.id === chats.activeId);

  const topBar: TopBarProps = {
    repoName: repo.name,
    chatTitle: openChat?.title ?? "New chat",
    onOpenRail: openDrawer,
    onOpenPalette: () => setPaletteOpen(true),
  };

  return (
    <div className="flex h-dvh overflow-hidden">
      <div className="hidden w-[228px] flex-shrink-0 lg:block">
        <Rail {...railProps} />
      </div>

      <div className="flex min-w-0 flex-1 flex-col lg:gap-2 lg:py-2 lg:pr-2">
        {notice && (
          <div role="status" className="flex animate-fade-in items-center gap-3 border-b border-dm-border bg-dm-surface pl-5 pr-2 text-sm lg:rounded-xl lg:border">
            <p className="min-w-0 flex-1 break-words py-2">{notice}</p>
            <button type="button" onClick={() => setNotice(null)} className="min-h-11 px-3 text-dm-text-2 transition-colors hover:text-dm-text-1">
              Dismiss
            </button>
          </div>
        )}
        <div ref={splitRef} className="group/split relative flex min-h-0 flex-1 lg:gap-2">
          {chats.loading || chats.loadFailed ? (
            <>
              <MainArea {...topBar}>
                <div className="flex flex-1 flex-col items-start gap-4 px-4 py-[26px] lg:px-7">
                  <p role="status" className="text-dm-text-2">
                    {chats.loading ? "Opening the chat…" : "Could not open this chat."}
                  </p>
                  {chats.loadFailed && openChat && (
                    <button
                      type="button"
                      onClick={() => chats.open(openChat)}
                      className="min-h-11 rounded-[9px] border border-dm-control px-5 font-semibold transition-colors hover:bg-dm-elevated"
                    >
                      Try again
                    </button>
                  )}
                </div>
              </MainArea>
              {wide && (
                <SideArea layout={codeLayout}>
                  <div className="flex min-w-0 flex-1 pt-[70px]"><CodeBars /></div>
                </SideArea>
              )}
            </>
          ) : (
            <Chat
              key={chats.chatKey}
              repo={repo}
              repoFiles={repoFiles}
              topBar={topBar}
              conversationId={chats.activeId ?? undefined}
              loadedConversation={chats.loaded ?? undefined}
              mode={mode}
              onModeChange={changeMode}
              onConversationCreated={chats.addCreated}
              onMessagesSaved={chats.refresh}
              onNewChat={chats.startNew}
              wide={wide}
              layout={codeLayout}
            />
          )}
        </div>
      </div>

      {drawerOpen && (
        <SidePanel side="left" label="Repositories and chats" onClosed={() => setDrawerOpen(false)}>
          {(close) => <Rail {...railProps} close={close} />}
        </SidePanel>
      )}
      {paletteOpen && <CommandPalette onClose={() => setPaletteOpen(false)} />}
      {confirmingDelete && (
        <DeleteRepoDialog
          repoPath={repoSlug(repo.git_url)}
          onCancel={() => setConfirmingDelete(false)}
          onConfirm={handleDelete}
        />
      )}
    </div>
  );
}
