"use client";

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CopyButton } from "@/components/CopyButton";
import { type Block, parseBlocks } from "@/lib/markdownBlocks";
import { CitationFlights } from "@/lib/search/flights";
import { InlineText } from "./InlineText";

type RenderCitation = (raw: string) => React.ReactNode;

/** A table with more columns scrolls sideways. */
const MAX_COLUMNS = 4;

const HEADING_CLASS = "mt-1 max-w-line font-semibold leading-[1.4] tracking-[-0.01em]";

function CodeBox({ code }: { code: string }) {
  return (
    <div className="flex items-start rounded-[10px] border border-dm-border bg-dm-base/60">
      <pre className="min-w-0 flex-1 overflow-x-auto px-4 py-3.5 font-mono text-[13.5px] leading-[1.65]">{code}</pre>
      <CopyButton text={code} label="Copy code" iconOnly />
    </div>
  );
}

/** A table as wide as the conversation. When its columns do not fit, every row becomes a list. */
function TableBox({ table, renderCitation }: { table: Extract<Block, { type: "table" }>; renderCitation: RenderCitation }) {
  const boxRef = useRef<HTMLDivElement>(null);
  /** The smallest width of the columns, measured while the table is shown. */
  const neededRef = useRef(0);
  const [asList, setAsList] = useState(false);
  const scrolls = table.header.length > MAX_COLUMNS;

  useLayoutEffect(() => {
    const box = boxRef.current;
    if (!box || scrolls) return;
    const checkWidth = () => {
      if (!asList) neededRef.current = box.scrollWidth;
      setAsList(neededRef.current > box.clientWidth);
    };
    checkWidth();
    const observer = new ResizeObserver(checkWidth);
    observer.observe(box);
    // The table can also grow by itself, for example when its font arrives.
    observer.observe(box.firstElementChild!);
    return () => observer.disconnect();
  }, [table, asList, scrolls]);

  if (asList && !scrolls) {
    return (
      <div ref={boxRef}>
        <ul className="border-b border-dm-border-strong text-[15px] leading-normal">
          {table.rows.map((row, index) => (
            <li key={index} className="flex flex-col gap-2 border-t border-dm-border-strong py-3">
              {table.header.map((name, column) => (
                <div key={column}>
                  <div className="text-sm font-semibold text-dm-text-2"><InlineText text={name} renderCitation={renderCitation} /></div>
                  <InlineText text={row[column] ?? ""} renderCitation={renderCitation} />
                </div>
              ))}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div ref={boxRef} className={scrolls ? "overflow-x-auto" : ""}>
      <table className="w-full border-collapse text-[15px] leading-normal">
        <thead>
          <tr>
            {table.header.map((cell, column) => (
              <th key={column} style={{ textAlign: table.align[column] }} className="pb-[9px] pr-4 align-bottom text-sm font-semibold text-dm-text-2 last:pr-0">
                <InlineText text={cell} renderCitation={renderCitation} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, index) => (
            <tr key={index} className="border-t border-dm-border-strong">
              {table.header.map((_, column) => (
                <td key={column} style={{ textAlign: table.align[column] }} className="py-2.5 pr-3.5 align-top last:pr-0">
                  <InlineText text={row[column] ?? ""} renderCitation={renderCitation} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BlockView({ block, renderCitation }: { block: Block; renderCitation: RenderCitation }) {
  switch (block.type) {
    case "heading": {
      const text = <InlineText text={block.text} renderCitation={renderCitation} />;
      if (block.level <= 2) return <h3 className={`${HEADING_CLASS} text-[17px]`}>{text}</h3>;
      return <h4 className={`${HEADING_CLASS} text-base`}>{text}</h4>;
    }
    case "code":
      return <CodeBox code={block.code} />;
    case "table":
      return <TableBox table={block} renderCitation={renderCitation} />;
    case "list": {
      const List = block.ordered ? "ol" : "ul";
      return (
        <List
          start={block.ordered ? block.start : undefined}
          className={`flex max-w-line flex-col gap-1.5 pl-6 marker:text-dm-text-3 ${block.ordered ? "list-decimal" : "list-disc"}`}
        >
          {block.items.map((item, index) => (
            <li key={index} style={{ marginLeft: `${item.depth * 20}px` }}>
              <InlineText text={item.text} renderCitation={renderCitation} />
            </li>
          ))}
        </List>
      );
    }
    case "quote":
      return (
        <blockquote className="flex flex-col gap-2.5 border-l-2 border-dm-control pl-4 text-dm-text-2">
          <BlockList blocks={block.blocks} renderCitation={renderCitation} />
        </blockquote>
      );
    case "rule":
      return <hr className="border-dm-border" />;
    case "paragraph":
      return <p className="max-w-line"><InlineText text={block.text} renderCitation={renderCitation} /></p>;
  }
}

function BlockList({ blocks, renderCitation }: { blocks: Block[]; renderCitation: RenderCitation }) {
  return blocks.map((block, index) => <BlockView key={index} block={block} renderCitation={renderCitation} />);
}

interface Props {
  text: string;
  renderCitation: RenderCitation;
  /** The answer is being written: its first citations fly in from the stack of cards. */
  live: boolean;
  stackRef: React.RefObject<SVGSVGElement | null>;
}

/** The markdown of an answer. Also works while the text is still arriving. */
export function AnswerText({ text, renderCitation, live, stackRef }: Props) {
  const boxRef = useRef<HTMLDivElement>(null);
  const flightsRef = useRef<CitationFlights | null>(null);
  const blocks = useMemo(() => parseBlocks(text), [text]);

  // Before the new text is painted, so that a citation is not seen in its place too early.
  useLayoutEffect(() => {
    flightsRef.current ??= new CitationFlights();
    flightsRef.current.check(boxRef.current!, stackRef.current, live);
  }, [text, live, stackRef]);
  useEffect(() => () => flightsRef.current?.stop(), []);

  return (
    // pre-line shows the line breaks inside a block.
    <div ref={boxRef} className="flex flex-col gap-[18px] whitespace-pre-line break-words">
      <BlockList blocks={blocks} renderCitation={renderCitation} />
    </div>
  );
}
