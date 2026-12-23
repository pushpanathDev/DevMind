import { useMemo } from "react";
import { CopyButton } from "@/components/CopyButton";
import { type Block, parseBlocks } from "@/lib/markdownBlocks";
import { InlineText } from "./InlineText";

type RenderCitation = (raw: string) => React.ReactNode;

const HEADING_CLASS = "mt-2 font-bold tracking-[-0.01em]";

function CodeBox({ code }: { code: string }) {
  return (
    <div className="flex items-start rounded-[10px] border border-dm-border bg-dm-base/60">
      <pre className="min-w-0 flex-1 overflow-x-auto px-4 py-3.5 font-mono text-[13.5px] leading-[1.65]">{code}</pre>
      <CopyButton text={code} label="Copy code" iconOnly />
    </div>
  );
}

function TableBox({ table, renderCitation }: { table: Extract<Block, { type: "table" }>; renderCitation: RenderCitation }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[15px] leading-normal">
        <thead>
          <tr>
            {table.header.map((cell, column) => (
              <th key={column} style={{ textAlign: table.align[column] }} className="py-2 pr-5 align-bottom font-semibold last:pr-0">
                <InlineText text={cell} renderCitation={renderCitation} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, index) => (
            <tr key={index} className="border-t border-dm-border-strong">
              {table.header.map((_, column) => (
                <td key={column} style={{ textAlign: table.align[column] }} className="py-2.5 pr-5 align-top last:pr-0">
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
      if (block.level <= 2) return <h3 className={`${HEADING_CLASS} text-xl`}>{text}</h3>;
      return <h4 className={`${HEADING_CLASS} text-[17px]`}>{text}</h4>;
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
          className={`flex flex-col gap-1.5 pl-6 marker:text-dm-text-3 ${block.ordered ? "list-decimal" : "list-disc"}`}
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
      return <p><InlineText text={block.text} renderCitation={renderCitation} /></p>;
  }
}

function BlockList({ blocks, renderCitation }: { blocks: Block[]; renderCitation: RenderCitation }) {
  return blocks.map((block, index) => <BlockView key={index} block={block} renderCitation={renderCitation} />);
}

/** The markdown of an answer. Also works while the text is still arriving. */
export function AnswerText({ text, renderCitation }: { text: string; renderCitation: RenderCitation }) {
  const blocks = useMemo(() => parseBlocks(text), [text]);
  return (
    // pre-line shows the line breaks inside a block.
    <div className="flex flex-col gap-3.5 whitespace-pre-line break-words text-[16.5px] leading-[1.65]">
      <BlockList blocks={blocks} renderCitation={renderCitation} />
    </div>
  );
}
