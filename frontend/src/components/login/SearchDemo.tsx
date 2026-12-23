const CODE = [
  "def _check_setup_finished(self, f_name: str) -> None:",
  "    if self._got_first_request:",
  "        raise AssertionError(",
  "            f\"The setup method '{f_name}' can no longer\"",
  '            " be called on the application. It has already"',
  '            " handled its first request, any changes will"',
  '            " not be applied consistently.\\n"',
  '            "Make sure all imports, decorators, functions,"',
  '            " etc. needed to set up the application are"',
  '            " done before running it."',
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
          When is it too late to add a route?
        </p>
        <div className="relative overflow-hidden rounded-l-[18px] border border-r-0 border-dm-border-strong bg-dm-base py-[18px] font-mono text-[15px] leading-[27px] text-dm-code">
          <div
            aria-hidden="true"
            className="absolute inset-x-0 top-[45px] h-[54px] animate-find-lines bg-found-lines"
          />
          <div className="relative whitespace-pre pl-6">
            {CODE.map((line) => (
              <div key={line}>{line}</div>
            ))}
          </div>
        </div>
        <p className="max-w-[34em] pr-6 text-lg leading-[1.55]">
          Once the app has handled its first request.{" "}
          <span className="inline-block rounded-lg border border-dm-accent bg-dm-accent-subtle px-[9px] py-px font-mono text-sm leading-[1.7] text-dm-accent">
            sansio/app.py:411-421
          </span>
        </p>
      </div>
    </section>
  );
}
