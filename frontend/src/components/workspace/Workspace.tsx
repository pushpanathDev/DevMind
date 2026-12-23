"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Chat } from "@/components/chat/Chat";
import { CommandPalette } from "@/components/CommandPalette";
import { DeleteRepoDialog } from "@/components/DeleteRepoDialog";
import { useConversations } from "@/hooks/useConversations";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import { useRepos } from "@/hooks/useRepos";
import { useWideScreen } from "@/hooks/useWideScreen";
import { getSavedMode, saveMode } from "@/lib/answerMode";
import { ApiError } from "@/lib/api";
import type { SourceSelection } from "@/lib/sources";
import type { ConversationMode, Repo } from "@/lib/types";
import { repoSlug } from "@/lib/utils";
import { IconRail } from "./IconRail";
import { MainArea, type TopBarProps } from "./MainArea";
import { Rail, type RailProps } from "./Rail";
import { SidePanel } from "./SidePanel";

interface Props {
  repo: Repo;
  onReindex: () => Promise<void>;
  onDelete: () => Promise<void>;
}

/** The page of a ready repo: rail, chat and, when a source is open, its code. */
export function Workspace({ repo, onReindex, onDelete }: Props) {
  const router = useRouter();
  const { repos } = useRepos();
  const chats = useConversations(repo.id);
  const [mode, setMode] = useState<ConversationMode>(getSavedMode);
  const wide = useWideScreen();
  /** The source whose code is open. */
  const [source, setSource] = useState<SourceSelection | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  /** A line above the chat, such as an action that failed. */
  const [notice, setNotice] = useState<string | null>(null);

  useKeyboardShortcuts({ onCommandPalette: () => setPaletteOpen(true) });

  const changeMode = (next: ConversationMode) => {
    setMode(next);
    saveMode(next);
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
      {source && wide ? (
        <IconRail onNewChat={chats.startNew} onOpenRail={openDrawer} />
      ) : (
        <div className="hidden w-[248px] flex-shrink-0 lg:block">
          <Rail {...railProps} />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col lg:gap-2 lg:py-2 lg:pr-2">
        {notice && (
          <div role="status" className="flex animate-fade-in items-center gap-3 border-b border-dm-border bg-dm-surface pl-5 pr-2 text-sm lg:rounded-2xl lg:border">
            <p className="min-w-0 flex-1 break-words py-2">{notice}</p>
            <button type="button" onClick={() => setNotice(null)} className="min-h-11 px-3 text-dm-text-2 transition-colors hover:text-dm-text-1">
              Dismiss
            </button>
          </div>
        )}
        <div className="flex min-h-0 flex-1 lg:gap-2">
          {chats.loading || chats.loadFailed ? (
            <MainArea {...topBar}>
              <div className="flex flex-1 flex-col items-center justify-center gap-4 px-5 text-center">
                <p role="status" className="text-dm-text-2">
                  {chats.loading ? "Opening the chat…" : "Could not open this chat."}
                </p>
                {chats.loadFailed && openChat && (
                  <button
                    type="button"
                    onClick={() => chats.open(openChat)}
                    className="min-h-12 rounded-xl border border-dm-control px-5 font-semibold transition-colors hover:bg-dm-elevated"
                  >
                    Try again
                  </button>
                )}
              </div>
            </MainArea>
          ) : (
            <Chat
              key={chats.chatKey}
              repo={repo}
              topBar={topBar}
              conversationId={chats.activeId ?? undefined}
              loadedConversation={chats.loaded ?? undefined}
              mode={mode}
              onModeChange={changeMode}
              onConversationCreated={chats.addCreated}
              onMessagesSaved={chats.refresh}
              wide={wide}
              source={source}
              onSourceChange={setSource}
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
