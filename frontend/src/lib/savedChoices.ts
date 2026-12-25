/** Reads a saved text. Storage can be blocked in the browser: then nothing is saved. */
export function readSaved(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeSaved(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Storage is blocked: the page works without it, but forgets the value.
  }
}

const HIDDEN_KEY = "devmind_code_hidden";

/** Whether the reader has hidden the code side. */
export function getCodeHidden(): boolean {
  return readSaved(HIDDEN_KEY) === "true";
}

export function saveCodeHidden(hidden: boolean): void {
  writeSaved(HIDDEN_KEY, String(hidden));
}

const SHARE_KEY = "devmind_code_share";

/** The share of the code side that the reader chose, or null when there is none. */
export function getCodeShare(): number | null {
  const share = Number(readSaved(SHARE_KEY));
  return share > 0 && share < 1 ? share : null;
}

export function saveCodeShare(share: number): void {
  writeSaved(SHARE_KEY, String(share));
}

const FOLDERS_KEY = "devmind_folders_";

/** The folders of a repo that the reader opened (true) or closed (false), by path. */
export function getFolderChoices(repoId: string): Record<string, boolean> {
  const choices: Record<string, boolean> = {};
  try {
    const saved = JSON.parse(readSaved(FOLDERS_KEY + repoId) ?? "{}");
    for (const path of Object.keys(saved)) {
      if (typeof saved[path] === "boolean") choices[path] = saved[path];
    }
  } catch {
    // The saved text is broken: the folders open as they do at first.
  }
  return choices;
}

export function saveFolderChoices(repoId: string, choices: Record<string, boolean>): void {
  writeSaved(FOLDERS_KEY + repoId, JSON.stringify(choices));
}
