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
const STYLES: Syntax = { words: new Set(), marks: new RegExp(`(/\\*)|((?!))|${STRING}|${WORD}`, "g") };
const HASH: Syntax = { words: new Set(), marks: new RegExp(`((?!))|(#.*)|${STRING}|${WORD}`, "g") };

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
        add(comment ? "comment" : string ? "string" : "keyword", end);
      } else {
        // A normal word stays in one plain part with the text around it.
        const plain = parts[parts.length - 1]?.kind === "plain" ? parts.pop()!.text : "";
        parts.push({ kind: "plain", text: plain + line.slice(done, end) });
        done = end;
      }
    }
    add("plain", line.length);
    colored.push(parts);
  }
  return colored;
}
