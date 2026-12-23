import { useEffect } from "react";

type ShortcutMap = {
  /** `/` key — focuses chat input (only when not already in an input) */
  onFocusChat?: () => void;
  /** Ctrl+K — open command palette */
  onCommandPalette?: () => void;
};

export function useKeyboardShortcuts({
  onFocusChat,
  onCommandPalette,
}: ShortcutMap) {
  useEffect(() => {
    function handler(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement)?.tagName?.toLowerCase();
      const inInput = tag === "input" || tag === "textarea" || (e.target as HTMLElement)?.isContentEditable;

      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        e.preventDefault();
        onCommandPalette?.();
        return;
      }

      // `/` focuses chat only when not already typing somewhere
      if (e.key === "/" && !inInput && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        onFocusChat?.();
      }
    }

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onFocusChat, onCommandPalette]);
}
