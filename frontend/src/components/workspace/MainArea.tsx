import { Menu, Search } from "lucide-react";

export interface TopBarProps {
  repoName: string;
  chatTitle: string;
  onOpenRail: () => void;
  onOpenPalette: () => void;
}

interface Props extends TopBarProps {
  /** On small screens: opens the sources of the latest answer. Set when there are any. */
  onOpenSources?: (button: HTMLElement) => void;
  children: React.ReactNode;
}

/** The rounded area of the chat with its top bar. */
export function MainArea({ repoName, chatTitle, onOpenRail, onOpenPalette, onOpenSources, children }: Props) {
  return (
    <main className="flex min-w-0 flex-[49_49_0%] flex-col overflow-hidden bg-dm-panel bg-glow-main lg:rounded-2xl lg:border lg:border-dm-border">
      <div className="flex h-[52px] flex-shrink-0 items-center gap-2 border-b border-dm-border px-2 lg:h-14 lg:gap-4 lg:pl-5 lg:pr-[11px]">
        <button
          type="button"
          onClick={onOpenRail}
          aria-label="Repositories and chats"
          className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-lg -outline-offset-2 lg:hidden"
        >
          <Menu aria-hidden="true" className="h-5 w-5" />
        </button>
        <h1 className="flex min-w-0 flex-1 gap-2 text-[15px]">
          <span className="max-w-full flex-shrink-0 truncate font-semibold lg:max-w-[50%]">{repoName}</span>
          <span aria-hidden="true" className="hidden text-dm-text-3 lg:inline">/</span>
          <span title={chatTitle} className="hidden min-w-0 truncate text-dm-text-2 lg:inline">{chatTitle}</span>
        </h1>
        {onOpenSources && (
          <button
            type="button"
            onClick={(e) => onOpenSources(e.currentTarget)}
            className="min-h-11 flex-shrink-0 rounded-[10px] border border-dm-border-strong px-3.5 text-sm font-semibold transition-colors hover:border-dm-control lg:hidden"
          >
            Sources
          </button>
        )}
        <button
          type="button"
          onClick={onOpenPalette}
          aria-keyshortcuts="Control+K"
          className="hidden h-[34px] w-[200px] flex-shrink-0 items-center gap-2 rounded-[10px] border border-dm-border-strong bg-dm-base/60 px-2.5 text-sm text-dm-text-3 transition-colors hover:border-dm-control hover:text-dm-text-2 lg:flex"
        >
          <Search aria-hidden="true" className="h-4 w-4" />
          Search
          <kbd className="ml-auto font-mono text-[13px]">Ctrl K</kbd>
        </button>
      </div>
      {children}
    </main>
  );
}
