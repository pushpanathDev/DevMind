import { useRef } from "react";
import { CornerDownLeft } from "lucide-react";
import type { StarterTab } from "@/lib/starterQuestions";

interface Props {
  tabs: StarterTab[];
  tab: number;
  onTabChange: (tab: number) => void;
  onAsk: (question: string) => void;
}

/** One box with tabs of questions that fit every repo. A click asks one. */
export function StarterQuestions({ tabs, tab, onTabChange, onAsk }: Props) {
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const open = tabs[tab] ?? tabs[0];
  if (!open) return null;

  const handleKeyDown = (e: React.KeyboardEvent) => {
    let next = -1;
    if (e.key === "ArrowRight") next = (tab + 1) % tabs.length;
    else if (e.key === "ArrowLeft") next = (tab + tabs.length - 1) % tabs.length;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = tabs.length - 1;
    if (next < 0) return;
    e.preventDefault();
    onTabChange(next);
    tabRefs.current[next]?.focus();
  };

  return (
    <div className="mt-5 overflow-hidden rounded-xl border border-dm-border-strong">
      <div role="tablist" aria-label="Kinds of questions" onKeyDown={handleKeyDown} className="grid grid-cols-2 gap-1 overflow-x-auto border-b border-dm-border p-1.5 min-[480px]:flex">
        {tabs.map((item, index) => (
          <button
            key={item.label}
            ref={(element) => { tabRefs.current[index] = element; }}
            type="button"
            role="tab"
            id={`starter-tab-${index}`}
            aria-selected={index === tab}
            aria-controls="starter-panel"
            tabIndex={index === tab ? 0 : -1}
            onClick={() => onTabChange(index)}
            className={`min-h-11 flex-shrink-0 rounded-lg px-2 text-[15px] font-semibold transition-colors min-[480px]:whitespace-nowrap min-[480px]:px-3 lg:min-h-9 ${
              index === tab ? "bg-dm-elevated" : "font-normal text-dm-text-2 hover:text-dm-text-1"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
      <ul id="starter-panel" role="tabpanel" aria-labelledby={`starter-tab-${tab}`}>
        {open.questions.map((question) => (
          <li key={question.text}>
            <button
              type="button"
              onClick={() => onAsk(question.text)}
              className="flex min-h-11 w-full items-center gap-3 px-4 py-2 text-left text-[15px] leading-[1.4] -outline-offset-2 transition-colors hover:bg-dm-elevated lg:min-h-[42px]"
            >
              <span className="min-w-0 flex-1 break-words">
                {question.parts.map((part, index) =>
                  part.code ? (
                    <code key={index} className="font-mono text-[13.5px] text-dm-accent">{part.text}</code>
                  ) : (
                    <span key={index}>{part.text}</span>
                  ),
                )}
              </span>
              <CornerDownLeft aria-hidden="true" className="h-3.5 w-3.5 flex-shrink-0 text-dm-text-3" />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
