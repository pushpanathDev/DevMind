"use client";

import Link from "next/link";
import { Book, ExternalLink, Plus, RotateCcw, Trash2, X } from "lucide-react";
import { Logo } from "@/components/Logo";
import { PendingLink } from "@/components/PendingLink";
import type { useConversations } from "@/hooks/useConversations";
import { useUser } from "@/hooks/useUser";
import type { Repo } from "@/lib/types";
import { ChatRow } from "./ChatRow";
import { RowMenu } from "./RowMenu";
import type { ClosePanel } from "./SidePanel";

export interface RailProps {
  repo: Repo;
  /** All repos of the user; empty until they are loaded. */
  repos: Repo[];
  chats: ReturnType<typeof useConversations>;
  onReindex: () => void;
  onDeleteRepo: () => void;
  /** An action that failed, as a message for the reader. */
  onProblem: (message: string) => void;
  /** Set when the rail is shown as a drawer. */
  close?: ClosePanel;
}

export function Rail({ repo, repos, chats, onReindex, onDeleteRepo, onProblem, close }: RailProps) {
  const { user, signOut } = useUser();
  const shownRepos = repos.length > 0 ? repos : [repo];

  // In the drawer an action waits until the drawer is closed.
  const run = (action: () => void) => (close ? close(action) : action());

  const openRepoMenu = [
    { label: "Re-index", icon: RotateCcw, onSelect: () => run(onReindex) },
    { label: "Open on GitHub", icon: ExternalLink, onSelect: () => window.open(repo.git_url, "_blank", "noopener") },
    { label: "Delete", icon: Trash2, danger: true, onSelect: () => run(onDeleteRepo) },
  ];

  return (
    <nav aria-label="Repositories and chats" className="flex h-full flex-col px-3 pb-2 pt-3 text-[14.5px]">
      <div className="flex min-h-11 items-center justify-between px-2.5">
        {/* The drawer has its own history entry; the next page takes its place. */}
        <Link href="/" replace={close !== undefined} className="flex min-h-11 items-center transition-colors hover:text-dm-text-2">
          <Logo />
        </Link>
        {close && (
          <button type="button" onClick={() => close()} aria-label="Close the menu" className="-mr-2 flex h-11 w-11 items-center justify-center text-dm-text-2">
            <X aria-hidden="true" className="h-5 w-5" />
          </button>
        )}
      </div>

      <button
        type="button"
        onClick={() => run(chats.startNew)}
        className="mt-3.5 flex min-h-11 w-full flex-shrink-0 items-center gap-2.5 rounded-[9px] border border-dm-border-strong bg-dm-surface px-2.5 font-semibold transition-colors hover:border-dm-control lg:min-h-10"
      >
        <Plus aria-hidden="true" className="h-[18px] w-[18px]" />
        New chat
      </button>

      <div className="mt-5 flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto">
        <section aria-labelledby="rail-repos">
          <h2 id="rail-repos" className="px-2.5 pb-1.5 text-[13px] text-dm-text-3">Repositories</h2>
          <ul className="flex flex-col gap-0.5">
            {shownRepos.map((item) => item.id === repo.id ? (
              <li key={item.id} className="flex items-center rounded-lg bg-dm-elevated">
                <span aria-current="page" className="flex min-h-11 min-w-0 flex-1 items-center gap-2.5 pl-2.5 font-semibold lg:min-h-[38px]">
                  <Book aria-hidden="true" className="h-4 w-4 flex-shrink-0" />
                  <span className="truncate" title={item.name}>{item.name}</span>
                </span>
                <RowMenu label={`Actions for ${item.name}`} items={openRepoMenu} />
              </li>
            ) : (
              <li key={item.id}>
                <Link
                  href={`/repos/${item.id}`}
                  prefetch
                  replace={close !== undefined}
                  className="flex min-h-11 items-center gap-2.5 rounded-lg px-2.5 text-dm-text-2 -outline-offset-2 transition-colors hover:bg-dm-elevated lg:min-h-[38px]"
                >
                  <Book aria-hidden="true" className="h-4 w-4 flex-shrink-0" />
                  <span className="truncate" title={item.name}>{item.name}</span>
                  <PendingLink />
                  {item.status !== "ready" && (
                    <span className="ml-auto text-[13px] text-dm-text-3">{item.status === "failed" ? "Failed" : "Indexing"}</span>
                  )}
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="rail-chats" className="pb-3">
          <h2 id="rail-chats" className="truncate px-2.5 pb-1.5 text-[13px] text-dm-text-3">Chats in {repo.name}</h2>
          {chats.conversations.length === 0 && (
            <p className="px-2.5 py-1 text-sm text-dm-text-3">
              {chats.listStatus === "loading" && "Loading your chats…"}
              {chats.listStatus === "failed" && "Could not load your chats."}
              {chats.listStatus === "ready" && "No chats yet."}
            </p>
          )}
          {chats.conversations.length === 0 && chats.listStatus === "failed" && (
            <button type="button" onClick={chats.refresh} className="min-h-11 px-2.5 text-sm font-semibold hover:text-dm-text-2">
              Try again
            </button>
          )}
          <ul className="flex flex-col gap-0.5">
            {chats.conversations.map((chat) => (
              <ChatRow
                key={chat.id}
                chat={chat}
                active={chat.id === chats.activeId}
                onOpen={() => run(() => chats.open(chat))}
                onRename={(title) => chats.rename(chat.id, title).catch(() => onProblem("Could not rename the chat. Please try again."))}
                onDelete={() => run(() => {
                  chats.remove(chat.id).catch(() => onProblem("Could not delete the chat. Please try again."));
                })}
              />
            ))}
          </ul>
        </section>
      </div>

      <div className="flex items-center justify-between gap-2 px-2.5 pt-1 text-dm-text-2">
        <span className="min-w-0 truncate">{user?.name}</span>
        <button type="button" onClick={signOut} className="min-h-11 flex-shrink-0 transition-colors hover:text-dm-text-1">
          Log out
        </button>
      </div>
    </nav>
  );
}
