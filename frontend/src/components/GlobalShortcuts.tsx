"use client";

import { useState } from "react";
import { CommandPalette } from "./CommandPalette";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";

/** Mounts the command palette and global Ctrl+K / Escape shortcuts. */
export function GlobalShortcuts() {
  const [paletteOpen, setPaletteOpen] = useState(false);

  useKeyboardShortcuts({
    onCommandPalette: () => setPaletteOpen(true),
    onEscape: () => setPaletteOpen(false),
  });

  return (
    <CommandPalette
      open={paletteOpen}
      onClose={() => setPaletteOpen(false)}
    />
  );
}
