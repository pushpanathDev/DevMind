"use client";

import { useState } from "react";

/** The two sources of the example. firstHit and lastHit are the highlighted lines. */
const SOURCES = [
  {
    citation: "requests_html.py:711-732",
    symbol: "BaseSession",
    firstHit: 0,
    lastHit: 0,
    code: [
      "class BaseSession(requests.Session):",
      '    """A consumable session, for cookie',
      "    persistence and connection pooling,",
      '    amongst other things."""',
    ],
  },
  {
    citation: "requests_html.py:810-845",
    symbol: "AsyncHTMLSession.request",
    firstHit: 3,
    lastHit: 4,
    code: [
      "def request(self, *args, **kwargs):",
      '    """Partial original request func and',
      '    run it in a thread."""',
      "    func = partial(super().request, *args, **kwargs)",
      "    return self.loop.run_in_executor(self.thread_pool, func)",
    ],
  },
];

/** A real answer, as fixed content. The citation buttons switch the code. */
export function ExampleAnswer() {
  const [active, setActive] = useState(1);
  const source = SOURCES[active];

  return (
    <section
      aria-label="Example answer"
      className="flex min-h-[600px] min-w-0 flex-[1_1_520px] flex-col justify-center gap-[18px] overflow-hidden bg-dm-panel bg-glow-example pb-12 pl-[clamp(18px,3vw,44px)] pt-[clamp(36px,5.4vw,84px)]"
    >
      <p className="text-balance pr-6 text-2xl font-semibold leading-tight tracking-[-0.02em]">
        Does AsyncHTMLSession use aiohttp?
      </p>
      <p className="max-w-[32em] pr-6 text-[17px] leading-[1.6]">
        No. It runs the normal <b>requests</b> call in a thread pool, so many pages can load at once
        without an async HTTP library.
      </p>
      <div className="flex flex-wrap gap-2 pr-6">
        {SOURCES.map(({ citation }, index) => (
          <button
            key={citation}
            type="button"
            onClick={() => setActive(index)}
            aria-pressed={index === active}
            className={`min-h-11 rounded-[10px] border px-[13px] font-mono text-sm transition-colors ${
              index === active
                ? "border-transparent bg-dm-accent/[.12] text-dm-accent"
                : "border-dm-control bg-dm-base text-dm-code hover:text-dm-text-1"
            }`}
          >
            {citation}
          </button>
        ))}
      </div>
      <div className="mt-1.5 overflow-hidden rounded-l-2xl border border-r-0 border-dm-border-strong bg-dm-base">
        <div className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-dm-border px-5 py-[13px] text-sm">
          <span className="font-mono">requests_html.py</span>
          <span className="text-dm-text-2">{source.symbol}</span>
        </div>
        {/* As high as the longer source, so the page does not move when the code changes. */}
        <div className="min-h-[154px] overflow-x-auto py-3.5 font-mono text-sm leading-[1.8]">
          <div key={active} className="w-max min-w-full animate-fade-in">
            {source.code.map((line, index) => (
              <div
                key={line}
                className={`whitespace-pre px-5 ${index >= source.firstHit && index <= source.lastHit ? "bg-dm-accent/[.13]" : ""}`}
              >
                {line}
              </div>
            ))}
          </div>
        </div>
      </div>
      <p className="pr-6 text-sm text-dm-text-2">
        A real question about psf/requests-html. Code shortened to fit.
      </p>
    </section>
  );
}
