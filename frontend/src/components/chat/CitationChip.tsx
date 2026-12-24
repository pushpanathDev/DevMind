import { type Citation, fileName, lineLabel } from "@/lib/sources";

interface Props {
  citation: Citation;
  /** Its code is open. */
  open: boolean;
  /** Missing when the cited lines are not in the sources. */
  onOpen?: (trigger: HTMLElement) => void;
}

const CHIP_CLASS =
  "mx-0.5 inline-flex max-w-full whitespace-nowrap rounded-[7px] px-2 py-px align-baseline font-mono text-[13px] leading-6";

export function CitationChip({ citation, open, onOpen }: Props) {
  const { path, lines } = citation;
  const range = lineLabel(lines.start, lines.end);
  const title = `${path}:${range}`;
  // Never broken: a name that is longer than a whole line is cut, its lines stay visible.
  const label = <><span className="min-w-0 truncate">{fileName(path)}</span><span className="flex-shrink-0">:{range}</span></>;

  if (!onOpen) {
    return <span title={title} className={`${CHIP_CLASS} bg-dm-elevated text-dm-text-3`}>{label}</span>;
  }
  return (
    <button
      type="button"
      data-citation=""
      onClick={(e) => onOpen(e.currentTarget)}
      title={title}
      aria-pressed={open}
      className={`${CHIP_CLASS} transition-colors ${
        open ? "bg-dm-accent text-dm-base" : "bg-dm-accent/[.12] text-dm-accent hover:bg-dm-accent/20"
      }`}
    >
      {label}
    </button>
  );
}
