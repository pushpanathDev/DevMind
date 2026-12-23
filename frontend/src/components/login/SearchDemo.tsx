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

/** A question, the code that answers it and the citation. Fixed content. */
export function SearchDemo() {
  return (
    <section
      aria-label="A search through real code"
      className="flex min-h-[560px] min-w-0 flex-[1.35_1_520px] flex-col justify-center overflow-hidden bg-dm-panel bg-glow-login"
    >
      <div className="flex flex-col gap-[22px] py-10 pl-[clamp(20px,5vw,76px)]">
        <p className="text-balance pr-6 text-[26px] font-semibold leading-tight tracking-[-0.02em]">
          What happens if I pass a wrong timeout to requests?
        </p>
        <div className="relative overflow-hidden rounded-l-[18px] border border-r-0 border-dm-border-strong bg-dm-base py-[18px] font-mono text-sm leading-[27px] text-dm-code">
          {/* Rests on the cited lines, 685-689. */}
          <div
            aria-hidden="true"
            className="absolute inset-x-0 top-[126px] h-[135px] animate-find-lines bg-found-lines"
          />
          <div className="relative whitespace-pre pl-6">
            {CODE.map((line) => (
              <div key={line}>{line}</div>
            ))}
          </div>
        </div>
        <p className="max-w-[34em] pr-6 text-lg leading-[1.55]">
          It raises a ValueError that explains the two accepted forms.{" "}
          <span className="inline-block rounded-lg bg-dm-accent/[.12] px-[9px] py-px font-mono text-sm leading-[1.7] text-dm-accent">
            adapters.py:685-689
          </span>
        </p>
      </div>
    </section>
  );
}
