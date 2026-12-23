import { X } from "lucide-react";

export const SIDE_ICON_CLASS =
  "flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-[9px] text-dm-code -outline-offset-2 transition-colors hover:bg-dm-elevated aria-disabled:cursor-default aria-disabled:bg-transparent aria-disabled:text-dm-control lg:h-9 lg:w-9";

interface Props {
  /** Set when the side is shown as a panel over the page. In a column the button to hide it takes this place. */
  onClose?: () => void;
  children: React.ReactNode;
}

/** The top row of the right side. */
export function SideHeader({ onClose, children }: Props) {
  return (
    <div className={`flex flex-shrink-0 items-start gap-1 border-b border-dm-border pl-[22px] text-[15px] ${onClose ? "pr-3.5" : "pr-[94px]"}`}>
      <div className="flex min-h-[55px] min-w-0 flex-1 items-center gap-1 max-sm:flex-wrap">{children}</div>
      {onClose && (
        <button type="button" onClick={onClose} aria-label="Close" title="Close" className={`mt-1.5 lg:mt-2.5 ${SIDE_ICON_CLASS}`}>
          <X aria-hidden="true" className="h-5 w-5" />
        </button>
      )}
    </div>
  );
}
