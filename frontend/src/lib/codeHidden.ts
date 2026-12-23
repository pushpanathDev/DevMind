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
