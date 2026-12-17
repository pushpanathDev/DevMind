"use client";

export function NavKButton() {
  return (
    <button
      className="ml-1 hidden sm:flex items-center gap-1.5 rounded-md border border-dm-border px-2 py-1 text-[11px] font-mono text-dm-text-3 cursor-pointer hover:border-dm-border-hover hover:text-dm-text-2 transition-colors"
      onClick={() =>
        window.dispatchEvent(
          new KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true }),
        )
      }
      title="Switch repository (Ctrl+K)"
    >
      <kbd className="text-[10px]">⌘K</kbd>
    </button>
  );
}
