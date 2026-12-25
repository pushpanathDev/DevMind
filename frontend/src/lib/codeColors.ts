/** Colours for the code panel: keywords, strings and comments, without a full parser. */
export type CodeKind = "plain" | "keyword" | "string" | "comment";

export interface CodePart {
  kind: CodeKind;
  text: string;
}

const PYTHON_WORDS =
  "False None True and as assert async await break class continue def del elif else except finally for from " +
  "global if import in is lambda nonlocal not or pass raise return try while with yield";
const C_WORDS =
  "abstract as async await break case catch class const continue def default defer delete do else enum export extends " +
  "false final finally fn for fun func function go if impl implements import in instanceof interface let match mut " +
  "namespace new nil null override package private protected pub public readonly return static struct super switch " +
  "this throw throws trait true try type typeof undefined use using val var void when where while yield";

const WORD = "([A-Za-z_$][\\w$]*)";
const STRING = `("(?:\\\\.|[^"\\\\])*"|'(?:\\\\.|[^'\\\\])*')`;

/** A group that never matches, for languages without this kind of comment. */
const NEVER = "((?!))";

interface Syntax {
  words: Set<string>;
  /** Groups: start of a block, comment to the end of the line, string, word. */
  marks: RegExp;
}

const PYTHON: Syntax = {
  words: new Set(PYTHON_WORDS.split(" ")),
  marks: new RegExp(`("""|''')|(#.*)|${STRING}|${WORD}`, "g"),
};
const C_LIKE: Syntax = {
  words: new Set(C_WORDS.split(" ")),
  marks: new RegExp(`(/\\*|\`)|(//.*)|${STRING}|${WORD}`, "g"),
};
const STYLES: Syntax = { words: new Set(), marks: new RegExp(`(/\\*)|${NEVER}|${STRING}|${WORD}`, "g") };
const HASH: Syntax = { words: new Set(), marks: new RegExp(`${NEVER}|(#.*)|${STRING}|${WORD}`, "g") };

/** Languages that are not listed keep one colour. */
const SYNTAX: Record<string, Syntax> = {
  python: PYTHON,
  javascript: C_LIKE, typescript: C_LIKE, tsx: C_LIKE, java: C_LIKE, c: C_LIKE, cpp: C_LIKE, c_sharp: C_LIKE,
  go: C_LIKE, rust: C_LIKE, kotlin: C_LIKE, swift: C_LIKE, scala: C_LIKE, php: C_LIKE, json: C_LIKE,
  css: STYLES, scss: STYLES, less: STYLES, sass: STYLES,
  ruby: HASH, yaml: HASH, toml: HASH,
};

/** Split every line into coloured parts. A docstring or block comment can run over many lines. */
export function colorCode(lines: string[], language: string): CodePart[][] {
  const syntax = SYNTAX[language];
  if (!syntax) return lines.map((text) => [{ kind: "plain", text }]);

  const colored: CodePart[][] = [];
  /** The mark that ends the open block, or null outside of a block. */
  let blockEnd: string | null = null;

  for (const line of lines) {
    const parts: CodePart[] = [];
    let done = 0;
    const add = (kind: CodeKind, end: number) => {
      if (end > done) parts.push({ kind, text: line.slice(done, end) });
      done = end;
    };
    const addBlock = (from: number) => {
      // A docstring reads like a comment. Only a template string is a string.
      const kind = blockEnd === "`" ? "string" : "comment";
      const end = line.indexOf(blockEnd!, from);
      add(kind, end < 0 ? line.length : end + blockEnd!.length);
      if (end >= 0) blockEnd = null;
    };

    if (blockEnd) addBlock(0);
    while (done < line.length) {
      syntax.marks.lastIndex = done;
      const match = syntax.marks.exec(line);
      if (!match) break;
      const [text, block, comment, string] = match;
      const end = match.index + text.length;
      if (block) {
        add("plain", match.index);
        blockEnd = block === "/*" ? "*/" : block;
        addBlock(end);
      } else if (comment || string || syntax.words.has(text)) {
        add("plain", match.index);
        let kind: CodeKind = "keyword";
        if (comment) kind = "comment";
        else if (string) kind = "string";
        add(kind, end);
      } else {
        // A normal word stays in one plain part with the text around it.
        const last = parts[parts.length - 1];
        if (last?.kind === "plain") {
          last.text += line.slice(done, end);
          done = end;
        } else {
          add("plain", end);
        }
      }
    }
    add("plain", line.length);
    colored.push(parts);
  }
  return colored;
}

function indentOf(text: string): number {
  return text.length - text.trimStart().length;
}

/** Lines of code without the indentation that all of them share. */
export function alignCode(lines: string[]): string[] {
  const texts = lines.map((line) => line.replaceAll("\t", "    "));
  const rest = texts.slice(1).filter((text) => text.trim() !== "");
  if (rest.length === 0) return texts.map((text) => text.trimStart());

  const smallest = Math.min(...rest.map(indentOf));
  let cut = Math.min(smallest, indentOf(texts[0]));
  if (indentOf(texts[0]) === 0) {
    // The first line of a method comes without its indentation, the other lines keep theirs.
    // A decorator or a closing bracket shows how deep the method is; if not, its body moves to 4.
    const sameDepth = texts[0].startsWith("@") || rest.some((text) => indentOf(text) === smallest && /^\s*[)\]}]/.test(text));
    cut = sameDepth ? smallest : Math.max(0, smallest - 4);
  }
  return texts.map((text) => text.slice(Math.min(cut, indentOf(text))));
}
