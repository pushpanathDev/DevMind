"use client";

import { useEffect, useRef } from "react";

/** Closes the panel, then runs the action. */
export type ClosePanel = (action?: () => void) => void;

interface Props {
  side: "left" | "right";
  label: string;
  onClosed: () => void;
  children: (close: ClosePanel) => React.ReactNode;
}

const SIDE_CLASS = {
  left: "ml-0 mr-auto w-[280px] animate-from-left border-r",
  right: "ml-auto mr-0 w-full animate-from-right border-l sm:w-[720px]",
};

/**
 * A panel over the page, mounted while it is open. The native dialog holds the focus and gives it back.
 * Opening adds a history entry, so the Back button closes the panel. Every way to close goes back once.
 */
export function SidePanel({ side, label, onClosed, children }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const closingRef = useRef(false);
  const actionRef = useRef<(() => void) | undefined>(undefined);
  const onClosedRef = useRef(onClosed);
  onClosedRef.current = onClosed;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (!dialog.open) {
      dialog.showModal();
      window.history.pushState(null, "");
    }
    const handleBack = () => {
      closingRef.current = true;
      dialog.close();
      onClosedRef.current();
      actionRef.current?.();
    };
    window.addEventListener("popstate", handleBack);
    return () => window.removeEventListener("popstate", handleBack);
  }, []);

  const close: ClosePanel = (action) => {
    if (closingRef.current) return;
    closingRef.current = true;
    actionRef.current = action;
    window.history.back();
  };

  return (
    <dialog
      ref={dialogRef}
      aria-label={label}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClose={() => close()}
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
      className={`my-0 h-dvh max-h-none max-w-full border-dm-border bg-dm-base p-0 text-dm-text-1 backdrop:bg-black/60 ${SIDE_CLASS[side]}`}
    >
      {children(close)}
    </dialog>
  );
}
