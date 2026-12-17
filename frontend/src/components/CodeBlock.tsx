"use client";

import { useState } from "react";
import { Copy, Check } from "lucide-react";

interface Props {
  code: string;
  language?: string;
  startLine?: number;
  scanLine?: boolean;
}

export function CodeBlock({ code, language, startLine = 1, scanLine = false }: Props) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const lines = code.split("\n");

  return (
    <div className={`overflow-hidden rounded-lg border border-dm-border bg-[#0c0c0e] font-mono text-[11px] ${scanLine ? "scan-container" : ""}`}>
      <div className="flex items-center justify-between border-b border-dm-border px-3 py-1.5 bg-dm-surface">
        <span className="text-[10px] text-dm-text-3">{language ?? "code"}</span>
        <button onClick={copy} className="p-0.5 text-dm-text-3 hover:text-dm-text-1 transition-colors">
          {copied ? <Check className="h-3 w-3 text-green-400" /> : <Copy className="h-3 w-3" />}
        </button>
      </div>
      <div className="overflow-x-auto p-3">
        <table className="w-full border-collapse">
          <tbody>
            {lines.map((line, i) => (
              <tr key={i} className="leading-5 group">
                <td className="select-none pr-4 text-right text-[10px] text-dm-text-3/30 w-6 group-hover:text-dm-text-3/60 transition-colors">
                  {startLine + i}
                </td>
                <td className="whitespace-pre text-[#c4c4ce] group-hover:text-dm-text-1 transition-colors">
                  {line}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
