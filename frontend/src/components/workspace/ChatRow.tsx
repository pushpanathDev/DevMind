"use client";

import { useRef, useState } from "react";
import { Pencil, Trash2 } from "lucide-react";
import type { ConversationOut } from "@/lib/types";
import { RowMenu } from "./RowMenu";

interface Props {
  chat: ConversationOut;
  active: boolean;
  onOpen: () => void;
  onRename: (title: string) => Promise<void>;
  onDelete: () => void;
}

export function ChatRow({ chat, active, onOpen, onRename, onDelete }: Props) {
  /** The new title while it is being edited. */
  const [draft, setDraft] = useState<string | null>(null);
  // Enter and leaving the field can both end the edit; only the first one counts.
  const endedRef = useRef(false);

  const startRename = () => {
    endedRef.current = false;
    setDraft(chat.title);
  };

  const endRename = async (save: boolean) => {
    if (endedRef.current) return;
    endedRef.current = true;
    const title = draft?.trim();
    if (save && title && title !== chat.title) await onRename(title);
    setDraft(null);
  };

  if (draft !== null) {
    return (
      <li>
        <input
          autoFocus
          value={draft}
          maxLength={200}
          aria-label={`New name for ${chat.title}`}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => endRename(true)}
          onKeyDown={(e) => {
            if (e.key === "Enter") void endRename(true);
            if (e.key === "Escape") {
              // Only the edit ends, not the drawer around it.
              e.preventDefault();
              void endRename(false);
            }
          }}
          className="min-h-11 w-full rounded-lg border border-dm-control bg-dm-surface px-2.5 text-base -outline-offset-2 lg:min-h-[38px] lg:text-[14.5px]"
        />
      </li>
    );
  }

  return (
    <li className={`flex items-center rounded-lg transition-colors hover:bg-dm-elevated ${active ? "bg-dm-elevated" : ""}`}>
      <button
        type="button"
        onClick={onOpen}
        aria-current={active ? "true" : undefined}
        className={`min-h-11 min-w-0 flex-1 rounded-lg py-2 pl-2.5 text-left leading-snug -outline-offset-2 lg:min-h-[38px] ${active ? "" : "text-dm-text-2"}`}
      >
        <span className="line-clamp-2 break-words">{chat.title}</span>
      </button>
      <RowMenu
        label={`Actions for ${chat.title}`}
        items={[
          { label: "Rename", icon: Pencil, onSelect: startRename },
          { label: "Delete", icon: Trash2, danger: true, onSelect: onDelete },
        ]}
      />
    </li>
  );
}
