"use client";

import { useEffect, useRef } from "react";

interface Props {
  repoPath: string;
  onCancel: () => void;
  onConfirm: () => void;
}

/** Native dialog: the browser keeps the focus inside, closes on Escape and restores the focus. */
export function DeleteRepoDialog({ repoPath, onCancel, onConfirm }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
  }, []);

  return (
    <dialog
      ref={dialogRef}
      onClose={onCancel}
      aria-labelledby="delete-title"
      className="m-auto w-[calc(100%-36px)] max-w-md animate-scale-in rounded-2xl border border-dm-border-strong bg-dm-surface p-6 text-dm-text-1 shadow-modal backdrop:bg-black/60"
    >
      <h2 id="delete-title" className="break-words text-xl font-bold tracking-[-0.02em]">
        Delete {repoPath}?
      </h2>
      <p className="mt-2 text-dm-text-2">
        The indexed code and all chats about this repo are removed for good.
      </p>
      <div className="mt-6 flex flex-wrap gap-2.5">
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          className="min-h-12 flex-1 rounded-xl border border-dm-control bg-dm-base px-5 font-semibold transition-colors hover:bg-dm-elevated"
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          className="min-h-12 flex-1 rounded-xl bg-red-400 px-5 font-bold text-dm-base transition-colors hover:bg-red-300"
        >
          Delete
        </button>
      </div>
    </dialog>
  );
}
