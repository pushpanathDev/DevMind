import { readSaved, writeSaved } from "./savedChoices";
import type { ConversationMode } from "./types";

const KEY = "devmind_answer_mode";

export function getSavedMode(): ConversationMode {
  return readSaved(KEY) === "agent" ? "agent" : "rag";
}

export function saveMode(mode: ConversationMode): void {
  writeSaved(KEY, mode);
}
