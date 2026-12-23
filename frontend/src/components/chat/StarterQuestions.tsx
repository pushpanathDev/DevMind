const GROUPS = [
  { title: "Get the overview", questions: ["What does this project do?", "How do the main parts fit together?"] },
  { title: "Follow the code", questions: ["What happens from the main entry point onwards?", "Where is the main entry point?"] },
  { title: "Check a behaviour", questions: ["How are errors handled?", "How is this project tested?"] },
];

/** Questions that fit every repo. A click asks one. */
export function StarterQuestions({ onAsk }: { onAsk: (question: string) => void }) {
  return (
    <div className="flex flex-col gap-[26px] pt-[26px]">
      {GROUPS.map((group) => (
        <section key={group.title}>
          <h3 className="mb-1 text-[13.5px] text-dm-text-3">{group.title}</h3>
          <ul className="-mx-2.5">
            {group.questions.map((question) => (
              <li key={question}>
                <button
                  type="button"
                  onClick={() => onAsk(question)}
                  className="min-h-11 w-full rounded-lg px-2.5 py-[7px] text-left text-[15px] leading-[1.4] -outline-offset-2 transition-colors hover:bg-dm-elevated lg:min-h-10"
                >
                  {question}
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
