import { ChevronLeft, ChevronRight, ExternalLink, X } from "lucide-react";
import { CopyButton } from "@/components/CopyButton";
import { PathText } from "@/components/PathText";
import { fileName, githubLink, linesToHighlight, type SourceSelection, symbolName } from "@/lib/sources";
import type { ContextChunk, Repo } from "@/lib/types";
import { SourceCode } from "./SourceCode";

interface Props {
  repo: Repo;
  /** The sources of one answer. */
  contexts: ContextChunk[];
  source: SourceSelection;
  onMove: (index: number) => void;
  onClose: () => void;
}

const ICON_CLASS =
  "flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-lg text-dm-text-2 -outline-offset-2 transition-colors hover:text-dm-text-1 aria-disabled:cursor-default aria-disabled:text-dm-control";

/** The code of one source, with the cited lines marked. */
export function CodePanel({ repo, contexts, source, onMove, onClose }: Props) {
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
    <div className="flex h-full min-w-0 flex-1 flex-col bg-dm-panel">
      <div className="flex flex-shrink-0 items-start gap-x-3 border-b border-dm-border py-1.5 pl-5 pr-2 max-sm:flex-wrap">
        <div className="min-w-0 flex-1 py-1 max-sm:basis-full max-sm:pt-2.5">
          <h2 className="flex flex-wrap items-baseline gap-x-2.5 [overflow-wrap:anywhere]">
            <span className="font-mono text-sm font-medium">{fileName(chunk.file)}</span>
            {symbol && <span className="text-sm text-dm-text-2">{symbol}</span>}
          </h2>
          <p className="text-[13px] leading-normal text-dm-text-3 [overflow-wrap:anywhere]"><PathText text={chunk.file} /></p>
        </div>
        <div className="flex max-sm:-ml-3 max-sm:flex-1">
          {/* aria-disabled keeps the focus on the button at both ends. */}
          <button type="button" onClick={() => !isFirst && onMove(index - 1)} aria-disabled={isFirst} aria-label="Previous source" title="Previous source" className={ICON_CLASS}>
            <ChevronLeft aria-hidden="true" className="h-5 w-5" />
          </button>
          <button type="button" onClick={() => !isLast && onMove(index + 1)} aria-disabled={isLast} aria-label="Next source" title="Next source" className={ICON_CLASS}>
            <ChevronRight aria-hidden="true" className="h-5 w-5" />
          </button>
          <CopyButton text={chunk.code} label="Copy the code" iconOnly />
          {link && (
            <a href={link} target="_blank" rel="noreferrer" aria-label="Open on GitHub" title="Open on GitHub" className={ICON_CLASS}>
              <ExternalLink aria-hidden="true" className="h-4 w-4" />
            </a>
          )}
          <button type="button" onClick={onClose} aria-label="Close the code" title="Close" className={`${ICON_CLASS} max-sm:ml-auto`}>
            <X aria-hidden="true" className="h-5 w-5" />
          </button>
        </div>
      </div>
      <SourceCode chunk={chunk} highlight={highlight} />
    </div>
  );
}
