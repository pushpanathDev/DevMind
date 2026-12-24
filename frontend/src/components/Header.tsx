"use client";

import { useState } from "react";
import Link from "next/link";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import { useUser } from "@/hooks/useUser";
import { CommandPalette } from "./CommandPalette";
import { Logo } from "./Logo";
import { SearchField } from "./SearchField";

/** The top bar of the home page and of a repo that is not ready. It also owns Ctrl+K. */
export function Header({ note }: { note?: string }) {
  const { user, signOut } = useUser();
  const [paletteOpen, setPaletteOpen] = useState(false);

  useKeyboardShortcuts({ onCommandPalette: () => setPaletteOpen(true) });

  return (
    <header className="flex min-h-16 flex-shrink-0 flex-wrap items-center gap-x-[22px] gap-y-2 px-page py-2">
      <Link href="/" className="flex min-h-11 items-center transition-colors hover:text-dm-text-2">
        <Logo />
      </Link>

      {note && (
        <p className="order-last basis-full text-[15px] text-dm-text-2 lg:order-none lg:ml-auto lg:basis-auto">
          {note}
        </p>
      )}

      <div className={`ml-auto flex items-center gap-3 sm:gap-[22px] ${note ? "lg:ml-0" : ""}`}>
        <SearchField onClick={() => setPaletteOpen(true)} />
        {user && <span className="hidden max-w-48 truncate text-[15px] sm:block">{user.name}</span>}
        <button
          type="button"
          onClick={signOut}
          className="min-h-11 whitespace-nowrap text-[15px] text-dm-text-2 transition-colors hover:text-dm-text-1"
        >
          Log out
        </button>
      </div>

      {paletteOpen && <CommandPalette onClose={() => setPaletteOpen(false)} />}
    </header>
  );
}
