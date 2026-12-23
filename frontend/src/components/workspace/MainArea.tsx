import { Maximize2, Menu, Minimize2, PanelRight, Search } from "lucide-react";
import { GAP_PX, type CodeLayout } from "@/lib/codeSplit";
import { SIDE_ICON_CLASS } from "./SideHeader";

export interface TopBarProps {
  repoName: string;
  chatTitle: string;
  onOpenRail: () => void;
  onOpenPalette: () => void;
}

interface Props extends TopBarProps {
  /** On small screens: the button that opens the right side as a panel. */
  sideButton?: { label: string; onClick: (button: HTMLElement) => void };
  children: React.ReactNode;
}

/** The left side: the conversation with its top bar. */
export function MainArea({ repoName, chatTitle, onOpenRail, onOpenPalette, sideButton, children }: Props) {
  return (
    <main className="flex min-w-0 flex-1 flex-col overflow-hidden bg-dm-chat bg-glow-main lg:rounded-xl lg:border lg:border-dm-border">
      <div className="flex h-[52px] flex-shrink-0 items-center gap-2 border-b border-dm-border px-2 lg:h-14 lg:gap-4 lg:pl-7 lg:pr-3.5">
        <button
          type="button"
          onClick={onOpenRail}
          aria-label="Repositories and chats"
          className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-lg -outline-offset-2 lg:hidden"
        >
          <Menu aria-hidden="true" className="h-5 w-5" />
        </button>
        <h1 className="flex min-w-0 flex-1 gap-2.5 text-[14.5px]">
          <span className="max-w-full flex-shrink-0 truncate font-semibold lg:max-w-[50%] lg:font-normal lg:text-dm-text-2">{repoName}</span>
          <span aria-hidden="true" className="hidden text-dm-text-3 lg:inline">/</span>
          <span title={chatTitle} className="hidden min-w-0 truncate font-semibold lg:inline">{chatTitle}</span>
        </h1>
        {sideButton && (
          <button
            type="button"
            onClick={(e) => sideButton.onClick(e.currentTarget)}
            className="min-h-11 flex-shrink-0 rounded-[9px] border border-dm-border-strong px-3.5 text-sm font-semibold transition-colors hover:border-dm-control lg:min-h-9"
          >
            {sideButton.label}
          </button>
        )}
        <button
          type="button"
          onClick={onOpenPalette}
          aria-keyshortcuts="Control+K"
          className="hidden h-[34px] w-[200px] flex-shrink-0 items-center gap-2 rounded-[9px] border border-dm-border-strong bg-dm-surface/70 px-2.5 text-[13.5px] text-dm-text-3 transition-colors hover:border-dm-control hover:text-dm-text-2 lg:flex"
        >
          <Search aria-hidden="true" className="h-4 w-4" />
          Search
          <kbd className="ml-auto font-sans text-xs">Ctrl K</kbd>
        </button>
      </div>
      {children}
    </main>
  );
}

interface SideAreaProps {
  layout: CodeLayout;
  children: React.ReactNode;
}

/** The right side as a column of the page. Hidden, it is a narrow strip that shows it again. */
export function SideArea({ layout, children }: SideAreaProps) {
  const { hidden, bigger } = layout;
  const label = hidden ? "Show code" : "Hide code";
  const sizeLabel = bigger ? "Restore size" : "Make code bigger";
  const SizeIcon = bigger ? Minimize2 : Maximize2;
  // The share is a CSS variable of the page, so that a drag does not render the chat.
  const basis = hidden ? "44px" : `calc((100% - ${GAP_PX}px) * var(--code-share, 0.54))`;
  return (
    <aside
      aria-label="Code"
      style={{ flex: `0 0 ${basis}` }}
      className="relative flex min-w-0 overflow-hidden rounded-xl border border-dm-border bg-dm-panel transition-[flex-basis] duration-200 ease-out group-data-[dragging=true]/split:transition-none"
    >
      {/* The same button hides and shows, so it keeps the focus. */}
      <button
        type="button"
        onClick={() => layout.onHiddenChange(!hidden)}
        aria-label={label}
        title={label}
        className={hidden
          ? "flex flex-1 flex-col items-center gap-3 rounded-xl py-3.5 text-sm text-dm-code -outline-offset-2 transition-colors hover:bg-dm-elevated"
          : `absolute right-3.5 top-2.5 ${SIDE_ICON_CLASS}`}
      >
        <PanelRight aria-hidden="true" className="h-[18px] w-[18px]" />
        {hidden && <span className="[writing-mode:vertical-rl]">Code</span>}
      </button>
      {!hidden && (
        <button
          type="button"
          onClick={() => layout.onBiggerChange(!bigger)}
          aria-label={sizeLabel}
          title={sizeLabel}
          className={`absolute right-[54px] top-2.5 ${SIDE_ICON_CLASS}`}
        >
          <SizeIcon aria-hidden="true" className="h-4 w-4" />
        </button>
      )}
      {!hidden && children}
    </aside>
  );
}
