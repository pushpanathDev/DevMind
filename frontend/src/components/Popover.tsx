"use client";

import { useEffect, useRef, useState } from "react";

interface Props {
  buttonRef: React.RefObject<HTMLButtonElement | null>;
  /** What the button shows. */
  button: React.ReactNode;
  /** The name of a button that shows only an icon. */
  label?: string;
  title?: string;
  buttonClass: string;
  /** Place and size of the panel. */
  panelClass: string;
  children: (close: () => void) => React.ReactNode;
}

/** A button with a small panel. Escape, a click outside or leaving with Tab closes the panel. */
export function Popover({ buttonRef, button, label, title, buttonClass, panelClass, children }: Props) {
  const [open, setOpen] = useState(false);
  const wrapperRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    panelRef.current?.scrollIntoView({ block: "nearest" });
    const closeOutside = (e: PointerEvent) => {
      if (!wrapperRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    return () => document.removeEventListener("pointerdown", closeOutside);
  }, [open]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "Escape" || !open) return;
    // Only this panel closes, not the drawer or the code around it.
    e.preventDefault();
    setOpen(false);
    buttonRef.current?.focus();
  };

  const closeWhenFocusLeaves = (e: React.FocusEvent) => {
    if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setOpen(false);
  };

  return (
    <div ref={wrapperRef} onKeyDown={handleKeyDown} onBlur={closeWhenFocusLeaves} className="relative flex-shrink-0">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-label={label}
        title={title}
        className={buttonClass}
      >
        {button}
      </button>
      {open && (
        <div
          ref={panelRef}
          className={`absolute z-10 animate-fade-in overflow-y-auto rounded-xl border border-dm-border-strong bg-dm-surface py-1 shadow-modal ${panelClass}`}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}
