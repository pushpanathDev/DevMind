import { Search } from "lucide-react";

/** The small search field of the top bars. On a phone it is only the icon. */
export function SearchField({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label="Search repositories"
      aria-keyshortcuts="Control+K"
      className="flex h-11 w-11 flex-shrink-0 items-center justify-center gap-2 rounded-[9px] border border-dm-border-strong bg-dm-surface text-[13.5px] text-dm-text-3 transition-colors hover:border-dm-control hover:text-dm-text-2 sm:h-[34px] sm:w-[200px] sm:justify-start sm:px-2.5"
    >
      <Search aria-hidden="true" className="h-4 w-4 flex-shrink-0" />
      <span className="hidden sm:inline">Search</span>
      <kbd className="ml-auto hidden font-sans text-xs sm:inline">Ctrl K</kbd>
    </button>
  );
}
