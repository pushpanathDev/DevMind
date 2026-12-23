"use client";

import { useRef } from "react";
import Link from "next/link";
import { CircleUserRound, FolderGit2, MessagesSquare, Plus } from "lucide-react";
import { LogoMark } from "@/components/Logo";
import { Popover } from "@/components/Popover";
import { useUser } from "@/hooks/useUser";

const ICON_CLASS =
  "flex h-11 w-11 items-center justify-center rounded-[10px] text-dm-text-2 -outline-offset-2 transition-colors hover:bg-dm-elevated hover:text-dm-text-1";

/** The narrow rail while code is open. The lists open as a drawer. */
export function IconRail({ onNewChat, onOpenRail }: { onNewChat: () => void; onOpenRail: () => void }) {
  const { user, signOut } = useUser();
  const accountRef = useRef<HTMLButtonElement>(null);

  return (
    <nav aria-label="Repositories and chats" className="flex w-16 flex-shrink-0 flex-col items-center gap-1 pb-2 pt-[18px]">
      <Link href="/" aria-label="Home" title="Home" className={ICON_CLASS}>
        <LogoMark className="h-[22px] w-[22px]" />
      </Link>
      <button type="button" onClick={onNewChat} aria-label="New chat" title="New chat" className={ICON_CLASS}>
        <Plus aria-hidden="true" className="h-5 w-5" />
      </button>
      <button type="button" onClick={onOpenRail} aria-label="Repositories" title="Repositories" className={ICON_CLASS}>
        <FolderGit2 aria-hidden="true" className="h-5 w-5" />
      </button>
      <button type="button" onClick={onOpenRail} aria-label="Chats" title="Chats" className={ICON_CLASS}>
        <MessagesSquare aria-hidden="true" className="h-5 w-5" />
      </button>
      <div className="mt-auto">
        <Popover
          buttonRef={accountRef}
          label="Account"
          title="Account"
          button={<CircleUserRound aria-hidden="true" className="h-5 w-5" />}
          buttonClass={ICON_CLASS}
          panelClass="bottom-0 left-full ml-1 w-52"
        >
          {() => (
            <>
              <p className="truncate px-3.5 py-2 text-sm text-dm-text-2">{user?.name}</p>
              <button
                type="button"
                onClick={signOut}
                className="min-h-11 w-full px-3.5 text-left text-sm -outline-offset-2 transition-colors hover:bg-dm-border"
              >
                Log out
              </button>
            </>
          )}
        </Popover>
      </div>
    </nav>
  );
}
