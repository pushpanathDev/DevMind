import type { MainPart, RepoFile } from "./types";

/** Real names from the repo, put into the starter questions. */
export interface StarterNames {
  file: string;
  name: string;
  other: string;
}

export interface StarterQuestion {
  /** The whole question, as it is asked. */
  text: string;
  /** The same text in pieces. The names are code. */
  parts: { text: string; code: boolean }[];
}

export interface StarterTab {
  label: string;
  questions: StarterQuestion[];
}

const TABS = [
  {
    label: "Understand",
    questions: ["What does this project do?", "What is {file} for?", "How do the main parts fit together?"],
  },
  {
    label: "Trace",
    questions: ["What happens from the main entry point onwards?", "How does {name} work, step by step?", "Where is {other} used?"],
  },
  {
    label: "Who calls it",
    questions: ["What calls {name}?", "Who uses {other}?", "What depends on {file}?"],
  },
  {
    label: "What can go wrong",
    questions: ["How are errors handled?", "Which errors can {file} raise?", "How is this project tested?"],
  },
];

function isPublic(symbol: string): boolean {
  return !symbol.startsWith("_");
}

/** The symbols are only names, so a name that starts with a capital counts as a class. */
function isClass(symbol: string): boolean {
  return /^[A-Z]/.test(symbol);
}

function hasClass(file: RepoFile): boolean {
  for (const symbol of file.symbols) {
    if (isPublic(symbol) && isClass(symbol)) return true;
  }
  return false;
}

/** The first public name of a file, a class before a function. */
function firstName(file: RepoFile): string | null {
  let found: string | null = null;
  for (const symbol of file.symbols) {
    if (!isPublic(symbol)) continue;
    if (isClass(symbol)) return symbol;
    if (found === null) found = symbol;
  }
  return found;
}

/**
 * Names for the questions. From the main parts: {name} is the first, {other} the first from another file and
 * {file} the file of {name}. Without two such files they come from the folder that is open at first (main):
 * {file} has the most definitions, a file with a class first. {name} and {other} come from two files.
 * Null when there are no fitting names.
 */
export function chooseNames(files: RepoFile[], main: string | null, parts: MainPart[] = []): StarterNames | null {
  for (const part of parts) {
    const first = parts[0];
    if (part.file === first.file) continue;
    const base = first.file.slice(first.file.lastIndexOf("/") + 1);
    return { file: base, name: first.symbol, other: part.symbol };
  }
  if (main === null) return null;
  const inMain: RepoFile[] = [];
  for (const file of files) {
    const end = file.path.lastIndexOf("/");
    const base = file.path.slice(end + 1);
    if (end < 0 || file.path.slice(0, end) !== main) continue;
    if (base.startsWith("__init__")) continue;
    inMain.push(file);
  }
  // Most definitions first, then by path, so that the choice does not depend on the order of the list.
  inMain.sort((a, b) => b.symbol_count - a.symbol_count || a.path.localeCompare(b.path));

  let chosen: RepoFile | null = null;
  for (const file of inMain) {
    if (hasClass(file)) {
      chosen = file;
      break;
    }
  }
  if (chosen === null && inMain.length > 0) chosen = inMain[0];
  if (chosen === null) return null;

  const names: string[] = [];
  for (const file of inMain) {
    const name = firstName(file);
    if (name !== null) names.push(name);
    if (names.length === 2) break;
  }
  if (names.length < 2) return null;
  return { file: chosen.path.slice(chosen.path.lastIndexOf("/") + 1), name: names[0], other: names[1] };
}

/** The tabs with their questions. Without names, only the questions that need none are kept. */
export function starterTabs(names: StarterNames | null): StarterTab[] {
  const tabs: StarterTab[] = [];
  for (const tab of TABS) {
    const questions: StarterQuestion[] = [];
    for (const template of tab.questions) {
      if (names === null && template.includes("{")) continue;
      const parts: StarterQuestion["parts"] = [];
      let text = "";
      for (const piece of template.split(/(\{\w+\})/)) {
        if (piece === "") continue;
        const key = piece.slice(1, -1) as keyof StarterNames;
        const isName = names !== null && piece.startsWith("{");
        const value = isName ? names[key] : piece;
        parts.push({ text: value, code: isName });
        text += value;
      }
      questions.push({ text, parts });
    }
    if (questions.length > 0) tabs.push({ label: tab.label, questions });
  }
  return tabs;
}
