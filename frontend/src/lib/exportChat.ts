import type { ChatMessage } from "./types";

/** Save the questions and answers of a chat as a markdown file. */
export function downloadChat(messages: ChatMessage[], repoName: string): void {
  const parts = [`# DevMind: ${repoName}`, `> Exported ${new Date().toLocaleString()}`];
  for (const msg of messages) {
    if (msg.role === "user") parts.push(`## You\n\n${msg.content}`);
    if (msg.role === "assistant" && msg.content) parts.push(`## DevMind\n\n${msg.content}`);
  }

  const url = URL.createObjectURL(new Blob([parts.join("\n\n")], { type: "text/markdown" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `devmind-${repoName}-chat.md`;
  link.click();
  URL.revokeObjectURL(url);
}
