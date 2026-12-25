import { readSaved, writeSaved } from "./savedChoices";

const KEY = "devmind_token";

export function getToken(): string | null {
  return readSaved(KEY);
}

export function setToken(token: string): void {
  writeSaved(KEY, token);
}

export function clearToken(): void {
  try {
    localStorage.removeItem(KEY);
  } catch {
    // Storage is blocked, so no token was saved.
  }
}

export function isAuthenticated(): boolean {
  return getToken() !== null;
}
