"use client";

import { useLayoutEffect, useRef } from "react";
import { codeLimits, dragSplit, effectiveShare, GAP_PX, keySplit, type CodeLayout } from "@/lib/codeSplit";

interface Drag {
  /** Distance of the pointer from the middle of the gap when it was grabbed. */
  offset: number;
  moved: boolean;
  result: { share: number; hide: boolean } | null;
  /** The element at the top of the conversation, and where it was. */
  anchor: Element | null;
  anchorTop: number;
}

/** The first block at the top of the conversation. */
function findAnchor(box: HTMLElement): Element | null {
  const rect = box.getBoundingClientRect();
  for (let y = rect.top + 8; y < rect.top + 200; y += 12) {
    let element = document.elementFromPoint(rect.left + 40, y);
    while (element && element !== box && getComputedStyle(element).display.startsWith("inline")) {
      element = element.parentElement;
    }
    if (element && element !== box && box.contains(element)) return element;
  }
  return null;
}

/** The area over the gap between the conversation and the code that can be dragged. */
export function ResizeHandle({ layout }: { layout: CodeLayout }) {
  const handleRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<Drag | null>(null);

  // The numbers for screen readers are the share of the conversation, in percent.
  useLayoutEffect(() => {
    const handle = handleRef.current;
    const box = handle?.parentElement;
    if (!handle || !box) return;
    const sync = () => {
      const { min, max } = codeLimits(box.clientWidth);
      const share = effectiveShare(box.clientWidth, layout.share, layout.bigger);
      handle.setAttribute("aria-valuenow", String(Math.round((1 - share) * 100)));
      handle.setAttribute("aria-valuemin", String(Math.round((1 - max) * 100)));
      handle.setAttribute("aria-valuemax", String(Math.round((1 - min) * 100)));
    };
    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(box);
    return () => observer.disconnect();
  }, [layout.share, layout.bigger]);

  const conversation = (box: HTMLElement) => box.querySelector<HTMLElement>("[data-conversation]");

  const move = (clientX: number) => {
    const drag = dragRef.current;
    const handle = handleRef.current;
    const box = handle?.parentElement;
    if (!drag || !handle || !box) return;
    const rect = box.getBoundingClientRect();
    const codeWidth = rect.right - (clientX - drag.offset) - GAP_PX / 2;
    drag.result = dragSplit(rect.width, codeWidth);
    drag.moved = true;
    box.style.setProperty("--code-share", String(drag.result.share));
    handle.setAttribute("aria-valuenow", String(Math.round((1 - drag.result.share) * 100)));

    // The text moves around, so the block at the top is put back where it was.
    const chat = conversation(box);
    if (chat && drag.anchor?.isConnected) {
      chat.scrollTop += drag.anchor.getBoundingClientRect().top - chat.getBoundingClientRect().top - drag.anchorTop;
    }
  };

  const start = (e: React.PointerEvent<HTMLDivElement>) => {
    const box = e.currentTarget.parentElement;
    if (!box || e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    const handleRect = e.currentTarget.getBoundingClientRect();
    const chat = conversation(box);
    const anchor = chat ? findAnchor(chat) : null;
    dragRef.current = {
      offset: e.clientX - (handleRect.left + handleRect.width / 2),
      moved: false,
      result: null,
      anchor,
      anchorTop: anchor && chat ? anchor.getBoundingClientRect().top - chat.getBoundingClientRect().top : 0,
    };
    box.dataset.dragging = "true";
  };

  const end = () => {
    const drag = dragRef.current;
    const box = handleRef.current?.parentElement;
    dragRef.current = null;
    if (box) delete box.dataset.dragging;
    if (!drag?.moved || !drag.result) return;
    if (drag.result.hide) layout.onHiddenChange(true);
    else layout.onShareChange(drag.result.share);
  };

  const press = (e: React.KeyboardEvent<HTMLDivElement>) => {
    const box = e.currentTarget.parentElement;
    if (!box) return;
    const share = keySplit(box.clientWidth, effectiveShare(box.clientWidth, layout.share, layout.bigger), e.key);
    if (share === null) return;
    e.preventDefault();
    layout.onShareChange(share);
  };

  return (
    <div
      ref={handleRef}
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize the conversation and the code"
      aria-valuenow={46}
      aria-valuemin={0}
      aria-valuemax={100}
      tabIndex={0}
      onPointerDown={start}
      onPointerMove={(e) => dragRef.current && move(e.clientX)}
      onPointerUp={end}
      onPointerCancel={end}
      onDoubleClick={layout.onShareReset}
      onKeyDown={press}
      style={{ left: `calc((100% - ${GAP_PX}px) * (1 - var(--code-share, 0.54)) - 2px)` }}
      className="group/handle absolute inset-y-0 z-10 w-3 cursor-col-resize touch-none transition-[left] duration-200 ease-out focus-visible:outline-none group-data-[dragging=true]/split:transition-none"
    >
      {/* The visible gap stays as it is. The line shows where the gap is. */}
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-1/2 w-0.5 -translate-x-1/2 rounded-full bg-dm-accent opacity-0 transition-opacity group-hover/handle:opacity-100 group-focus-visible/handle:opacity-100 group-data-[dragging=true]/split:opacity-100"
      />
    </div>
  );
}
