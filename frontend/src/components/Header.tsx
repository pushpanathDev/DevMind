"use client";

import { useState } from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import { useUser } from "@/hooks/useUser";
import type { User } from "@/lib/types";
import { CommandPalette } from "./CommandPalette";
import { Logo } from "./Logo";

function UserName({ user }: { user: User }) {
  const initials = user.name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");

  return (
    <span className="flex items-center gap-2.5 text-[15px]">
      {user.avatar_url ? (
        <img
          src={user.avatar_url}
          alt={`${user.name} avatar`}
          className="h-7 w-7 rounded-full border border-dm-border-strong object-cover"
        />
      ) : (
        <span
          aria-hidden="true"
          className="flex h-7 w-7 items-center justify-center rounded-full border border-dm-border-strong bg-dm-elevated text-[13px] font-semibold text-dm-text-2"
        >
          {initials || "?"}
        </span>
      )}
      <span className="hidden max-w-48 truncate sm:block">{user.name}</span>
    </span>
  );
}

/** The top bar of the home and repo pages. It also owns Ctrl+K. */
export function Header({ note }: { note?: string }) {
  const { user, signOut } = useUser();
  const [paletteOpen, setPaletteOpen] = useState(false);

  useKeyboardShortcuts({
    onCommandPalette: () => setPaletteOpen(true),
    onEscape: () => setPaletteOpen(false),
  });

  return (
    <header className="flex flex-shrink-0 flex-wrap items-center gap-x-7 gap-y-2 px-page py-3.5">
      <Link href="/" className="flex min-h-11 items-center transition-colors hover:text-dm-accent">
        <Logo />
      </Link>

      {note && (
        <p className="order-last basis-full text-[15px] text-dm-text-2 lg:order-none lg:ml-auto lg:basis-auto">
          {note}
        </p>
      )}

      <div className={`ml-auto flex items-center gap-3 sm:gap-7 ${note ? "lg:ml-0" : ""}`}>
        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          aria-label="Jump to a repo"
          aria-keyshortcuts="Control+K"
          className="flex min-h-11 min-w-11 items-center justify-center rounded-[10px] border border-dm-border-strong text-sm text-dm-text-2 transition-colors hover:border-dm-control hover:text-dm-text-1 sm:px-3.5"
        >
          <Search aria-hidden="true" className="h-4 w-4 sm:hidden" />
          <span className="hidden sm:inline">Jump to a repo</span>
          <kbd className="ml-2 hidden font-mono text-[13px] text-dm-text-1 sm:inline">Ctrl K</kbd>
        </button>
        {user && <UserName user={user} />}
        <button
          type="button"
          onClick={signOut}
          className="min-h-11 whitespace-nowrap text-[15px] text-dm-text-2 transition-colors hover:text-dm-accent"
        >
          Log out
        </button>
      </div>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </header>
  );
}
