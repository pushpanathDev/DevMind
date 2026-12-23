import { Fragment } from "react";
import { PathText } from "@/components/PathText";

/** Inline code, [file:10-45], **bold** and *italic*, in this order. */
const MARKS = /(`[^`]+`|\[[^\]\n]+?:\d+-\d+\]|\*\*[\s\S]+?\*\*|\*[^*\s](?:[^*]*[^*\s])?\*)/g;

interface Props {
  text: string;
  renderCitation: (raw: string) => React.ReactNode;
}

/** The text of one block with its inline marks. */
export function InlineText({ text, renderCitation }: Props) {
  const renderPart = (part: string, index: number) => {
    // split() puts the marks at the odd places.
    if (index % 2 === 0) return <PathText text={part} />;
    if (part.startsWith("`")) {
      return <code className="font-mono text-[14.5px] [overflow-wrap:break-word]"><PathText text={part.slice(1, -1)} /></code>;
    }
    if (part.startsWith("[")) return renderCitation(part.slice(1, -1));
    if (part.startsWith("**")) {
      return <b><InlineText text={part.slice(2, -2)} renderCitation={renderCitation} /></b>;
    }
    return <em>{part.slice(1, -1)}</em>;
  };

  return text.split(MARKS).map((part, index) => <Fragment key={index}>{renderPart(part, index)}</Fragment>);
}
