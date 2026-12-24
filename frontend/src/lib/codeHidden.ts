const KEY = "devmind_code_hidden";

/** Whether the reader has hidden the code side. */
export function getCodeHidden(): boolean {
  try {
    return localStorage.getItem(KEY) === "true";
  } catch {
    return false;
  }
}

export function saveCodeHidden(hidden: boolean): void {
  try {
    localStorage.setItem(KEY, String(hidden));
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

const SHARE_KEY = "devmind_code_share";

/** The share of the code side that the reader chose, or null when there is none. */
export function getCodeShare(): number | null {
  try {
    const share = Number(localStorage.getItem(SHARE_KEY));
    return share > 0 && share < 1 ? share : null;
  } catch {
    return null;
  }
}

export function saveCodeShare(share: number): void {
  try {
    localStorage.setItem(SHARE_KEY, String(share));
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

const FOLDERS_KEY = "devmind_folders_";

/** The folders of a repo that the reader opened (true) or closed (false), by path. */
export function getFolderChoices(repoId: string): Record<string, boolean> {
  const choices: Record<string, boolean> = {};
  try {
    const saved = JSON.parse(localStorage.getItem(FOLDERS_KEY + repoId) ?? "{}");
    for (const path of Object.keys(saved)) {
      if (typeof saved[path] === "boolean") choices[path] = saved[path];
    }
  } catch {
    // Nothing saved, or storage is unavailable.
  }
  return choices;
}

export function saveFolderChoices(repoId: string, choices: Record<string, boolean>): void {
  try {
    localStorage.setItem(FOLDERS_KEY + repoId, JSON.stringify(choices));
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}
