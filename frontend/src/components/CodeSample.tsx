/** src/requests/adapters.py of psf/requests, lines 681-689. */
const CODE = [
  "if isinstance(timeout, tuple):",
  "    try:",
  "        connect, read = timeout",
  "        resolved_timeout = TimeoutSauce(connect=connect, read=read)",
  "    except ValueError:",
  "        raise ValueError(",
  '            f"Invalid timeout {timeout}. Pass a (connect, read) timeout tuple, "',
  '            f"or a single float to set both timeouts to the same value."',
  "        )",
];

const QUESTION = "What happens if I pass a wrong timeout to requests?";

const BOX_COLOR = "border-white/[.09] bg-[rgba(9,10,13,.8)]";

/**
 * A question, the code that answers it and the citation. Fixed content.
 * The bar moves down to the cited lines, then the answer appears. It repeats.
 * "side" is the section of the home page, "stacked" the panel of the login page.
 */
export function CodeSample({ layout }: { layout: "side" | "stacked" }) {
  const side = layout === "side";

  const question = (
    <h2
      className={
        side
          ? "text-balance text-[21px] font-bold leading-[1.32] tracking-[-0.015em]"
          : "pr-5 text-[22px] font-bold tracking-[-0.015em]"
      }
    >
      {QUESTION}
    </h2>
  );

  // The bar rests on lines 5 and 6, the cited ones, 16px below the top of the box.
  const code = (
    <div
      className={
        side
          ? `self-stretch border-t ${BOX_COLOR} min-[800px]:mt-7 min-[800px]:rounded-tl-xl min-[800px]:border-l`
          : `rounded-l-xl border border-r-0 ${BOX_COLOR}`
      }
    >
      <div
        className={`relative overflow-hidden py-4 font-mono leading-[27px] ${side ? "text-sm" : "text-[14.5px]"}`}
      >
        <div
          aria-hidden="true"
          className="absolute inset-x-0 top-[124px] h-[54px] animate-find-lines bg-found-lines"
        />
        {CODE.map((line) => (
          <div key={line} className="relative whitespace-pre px-[22px]">{line}</div>
        ))}
      </div>
    </div>
  );

  const answer = (
    <p
      className={`animate-say ${side ? "text-base leading-[1.6]" : "pr-5 text-[16.5px]"}`}
    >
      It raises a ValueError that explains the two accepted forms.{" "}
      <span className="whitespace-nowrap rounded-[7px] bg-dm-accent/[.12] px-2 py-[3px] font-mono text-[13px] text-dm-accent">
        adapters.py:685-689
      </span>
    </p>
  );

  if (side) {
    return (
      <section
        aria-label="An example question about real code"
        className="grid min-h-[330px] flex-1 grid-cols-1 items-center overflow-hidden rounded-[14px] border border-dm-border bg-dm-panel bg-glow-demo min-[800px]:grid-cols-[minmax(0,4fr)_minmax(0,7fr)]"
      >
        <div className="flex flex-col gap-3.5 px-5 py-7 min-[800px]:px-9">
          {question}
          {answer}
        </div>
        {code}
      </section>
    );
  }

  return (
    <section
      aria-label="An example question about real code"
      className="flex min-w-0 flex-col justify-center gap-5 overflow-hidden bg-dm-panel bg-glow-demo py-12 pl-[clamp(20px,5vw,64px)] lg:py-0"
    >
      {question}
      {code}
      {answer}
    </section>
  );
}
