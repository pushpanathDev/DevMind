import { ChevronLeft, ChevronRight, ExternalLink, Files } from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { fileName, githubLink, linesToHighlight, type SourceSelection, symbolName } from "@/lib/sources";
import type { ContextChunk, Repo } from "@/lib/types";
import { SIDE_ICON_CLASS, SideHeader } from "./SideHeader";
import { SourceCode } from "./SourceCode";

interface Props {
  repo: Repo;
  /** The sources of one answer. */
  contexts: ContextChunk[];
  source: SourceSelection;
  onMove: (index: number) => void;
  onOpenFiles: () => void;
  onClose?: () => void;
}

/** The code of one source, with the cited lines marked. */
export function CodePanel({ repo, contexts, source, onMove, onOpenFiles, onClose }: Props) {
  const { index, lines } = source;
  const chunk = contexts[index];
  const highlight = linesToHighlight(chunk, lines);
  const symbol = symbolName(chunk);
  const isFirst = index === 0;
  const isLast = index === contexts.length - 1;
  const link = githubLink(
    repo.git_url, repo.last_commit_sha, chunk.file, highlight ?? { start: chunk.start_line, end: chunk.end_line },
  );

  return (
    <div className="flex min-w-0 flex-1 flex-col [container-type:inline-size]">
      <SideHeader onClose={onClose}>
        <h2 title={chunk.file} className="flex min-w-[10rem] flex-[1_1_0] items-baseline gap-2.5 max-sm:basis-full max-sm:pt-3">
          <span className="min-w-0 truncate font-semibold">{fileName(chunk.file)}</span>
          {symbol && (
            <span className="min-w-0 flex-shrink-[3] truncate text-sm text-dm-text-2 [@container_(max-width:520px)]:hidden">
              {symbol}
            </span>
          )}
        </h2>
        <div className="flex items-center gap-1 max-sm:-ml-3">
          {/* Under 520px the name needs the room: "Files" becomes an icon. */}
          <button
            type="button"
            onClick={onOpenFiles}
            title="Files"
            className="flex min-h-11 items-center justify-center rounded-[9px] px-2.5 text-sm font-semibold text-dm-code -outline-offset-2 transition-colors hover:bg-dm-elevated lg:min-h-9 [@container_(max-width:520px)]:w-11 [@container_(max-width:520px)]:px-0 lg:[@container_(max-width:520px)]:w-9"
          >
            <Files aria-hidden="true" className="hidden h-4 w-4 [@container_(max-width:520px)]:block" />
            <span className="[@container_(max-width:520px)]:sr-only">Files</span>
          </button>
          {/* aria-disabled keeps the focus on the button at both ends. */}
          <button type="button" onClick={() => !isFirst && onMove(index - 1)} aria-disabled={isFirst} aria-label="Previous source" title="Previous source" className={SIDE_ICON_CLASS}>
            <ChevronLeft aria-hidden="true" className="h-[18px] w-[18px]" />
          </button>
          <button type="button" onClick={() => !isLast && onMove(index + 1)} aria-disabled={isLast} aria-label="Next source" title="Next source" className={SIDE_ICON_CLASS}>
            <ChevronRight aria-hidden="true" className="h-[18px] w-[18px]" />
          </button>
          <CopyButton text={chunk.code} label="Copy the code" iconOnly />
          {link && (
            <a href={link} target="_blank" rel="noreferrer" aria-label="Open on GitHub" title="Open on GitHub" className={SIDE_ICON_CLASS}>
              <ExternalLink aria-hidden="true" className="h-4 w-4" />
            </a>
          )}
        </div>
      </SideHeader>
      <SourceCode chunk={chunk} highlight={highlight} />
    </div>
  );
}
