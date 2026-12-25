/** The blocks of an answer. Inline marks such as bold and citations stay in the text. */
export type Block =
  | { type: "heading"; level: number; text: string }
  | { type: "code"; code: string }
  | { type: "table"; header: string[]; align: Align[]; rows: string[][] }
  | { type: "list"; ordered: boolean; start: number; items: ListItem[] }
  | { type: "quote"; blocks: Block[] }
  | { type: "rule" }
  | { type: "paragraph"; text: string };

type Align = "left" | "center" | "right";

interface ListItem {
  text: string;
  /** 0 for a top-level item. */
  depth: number;
}

const FENCE = /^\s*```/;
const HEADING = /^(#{1,6})\s+(.*)/;
const QUOTE = /^ {0,3}> ?(.*)$/;
const RULE = /^---+$/;
const BULLET = /^(\s*)[-*]\s+(.*)/;
const NUMBERED = /^(\s*)(\d+)\.\s+(.*)/;
/** Inline code, which stays as it is, or a line break. */
const CODE_OR_BREAK = /(`[^`]+`)|\s*<br\s*\/?>\s*/gi;
const DELIMITER_CELL = /^:?-{3,}:?$/;

/** Turn <br> into a new line, but not inside inline code. */
function withBreaks(text: string): string {
  return text.replace(CODE_OR_BREAK, (_, code?: string) => code ?? "\n").trim();
}

/** The cells of a table row. A bar written as \| belongs to the cell. */
function splitRow(row: string): string[] {
  const cells: string[] = [];
  let cell = "";
  const text = row.trim().replace(/^\|/, "").replace(/\|$/, "");
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "\\" && text[i + 1] === "|") {
      cell += "|";
      i++;
    } else if (text[i] === "|") {
      cells.push(withBreaks(cell));
      cell = "";
    } else {
      cell += text[i];
    }
  }
  cells.push(withBreaks(cell));
  return cells;
}

function cellAlign(cell: string): Align {
  if (!cell.endsWith(":")) return "left";
  return cell.startsWith(":") ? "center" : "right";
}

function isTableStart(line: string, next: string | undefined): boolean {
  if (!line.includes("|") || next === undefined) return false;
  const cells = splitRow(next);
  return cells.length > 1 && cells.every((cell) => DELIMITER_CELL.test(cell));
}

/** Split an answer into blocks. A code block that is still streaming runs to the end of the text. */
export function parseBlocks(text: string): Block[] {
  const lines = text.split("\n");
  const blocks: Block[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (FENCE.test(line)) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !FENCE.test(lines[i])) {
        code.push(lines[i]);
        i++;
      }
      i++;
      blocks.push({ type: "code", code: code.join("\n") });
      continue;
    }

    if (QUOTE.test(line)) {
      const quoted: string[] = [];
      let match = line.match(QUOTE);
      while (match) {
        quoted.push(match[1]);
        i++;
        match = i < lines.length ? lines[i].match(QUOTE) : null;
      }
      blocks.push({ type: "quote", blocks: parseBlocks(quoted.join("\n")) });
      continue;
    }

    if (isTableStart(line, lines[i + 1])) {
      const align = splitRow(lines[i + 1]).map(cellAlign);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i].includes("|")) {
        rows.push(splitRow(lines[i]));
        i++;
      }
      blocks.push({ type: "table", header: splitRow(line), align, rows });
      continue;
    }

    const bullet = BULLET.test(line);
    const numbered = line.match(NUMBERED);
    if (bullet || numbered) {
      const pattern = bullet ? BULLET : NUMBERED;
      const items: ListItem[] = [];
      let match = line.match(pattern);
      while (match) {
        // Two spaces are one level, and the page shows at most 3.
        const depth = Math.min(3, Math.floor(match[1].length / 2));
        // Both patterns have the text in their last group.
        items.push({ text: withBreaks(match[match.length - 1]), depth });
        i++;
        match = i < lines.length ? lines[i].match(pattern) : null;
      }
      blocks.push({ type: "list", ordered: !bullet, start: numbered ? Number(numbered[2]) : 1, items });
      continue;
    }

    const heading = line.match(HEADING);
    if (heading) blocks.push({ type: "heading", level: heading[1].length, text: withBreaks(heading[2]) });
    else if (RULE.test(line)) blocks.push({ type: "rule" });
    else if (withBreaks(line) !== "") blocks.push({ type: "paragraph", text: withBreaks(line) });
    i++;
  }
  return blocks;
}
