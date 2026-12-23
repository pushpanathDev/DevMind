"use client";

import { useRef } from "react";
import { MoreHorizontal, type LucideIcon } from "lucide-react";
import { Popover } from "@/components/Popover";

export interface MenuItem {
  label: string;
  icon: LucideIcon;
  danger?: boolean;
  onSelect: () => void;
}

const ITEM_CLASS =
  "flex min-h-11 w-full items-center gap-3 px-3.5 text-left text-sm -outline-offset-2 transition-colors hover:bg-dm-border";

/** The "more" button of a row in the rail and the actions it opens. */
export function RowMenu({ label, items }: { label: string; items: MenuItem[] }) {
  const buttonRef = useRef<HTMLButtonElement>(null);

  return (
    <Popover
      buttonRef={buttonRef}
      label={label}
      button={<MoreHorizontal aria-hidden="true" className="h-4 w-4" />}
      buttonClass="flex h-11 w-11 items-center justify-center lg:h-9 lg:w-9 rounded-lg text-dm-text-3 -outline-offset-2 transition-colors hover:text-dm-text-1"
      panelClass="right-0 top-full w-48"
    >
      {(close) => (
        <ul>
          {items.map(({ label: name, icon: Icon, danger, onSelect }) => (
            <li key={name}>
              <button
                type="button"
                onClick={() => {
                  close();
                  onSelect();
                }}
                className={`${ITEM_CLASS} ${danger ? "text-red-400" : ""}`}
              >
                <Icon aria-hidden="true" className="h-4 w-4 flex-shrink-0" />
                {name}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Popover>
  );
}
