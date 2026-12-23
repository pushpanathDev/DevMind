import type { ConversationMode } from "./types";

const KEY = "devmind_answer_mode";

export function getSavedMode(): ConversationMode {
  try {
    return localStorage.getItem(KEY) === "agent" ? "agent" : "rag";
  } catch {
    return "rag";
  }
}

export function saveMode(mode: ConversationMode): void {
  try {
    localStorage.setItem(KEY, mode);
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}
