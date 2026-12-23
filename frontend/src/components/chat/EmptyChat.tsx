const SUGGESTIONS = [
  "What does this project do?",
  "Where is the main entry point?",
  "How do the main parts fit together?",
  "How is this project tested?",
];

export function EmptyChat({ repoName, onAsk }: { repoName: string; onAsk: (question: string) => void }) {
  return (
    <div className="flex flex-col gap-[22px]">
      <h2 className="break-words text-[clamp(40px,5vw,64px)] font-bold leading-[.98] tracking-[-0.045em]">{repoName}</h2>
      <p className="text-lg leading-[1.55] text-dm-text-2">
        Ask about the code. Every answer shows the file and lines it came from.
      </p>
      <ul className="border-b border-dm-border">
        {SUGGESTIONS.map((question) => (
          <li key={question}>
            <button
              type="button"
              onClick={() => onAsk(question)}
              className="min-h-[52px] w-full border-t border-dm-border py-3 text-left text-base text-dm-text-1 -outline-offset-2 transition-colors hover:bg-dm-elevated"
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
