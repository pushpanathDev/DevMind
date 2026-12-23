/** Indentation and width of the bars, in percent. A width of 0 is an empty line. */
const PATTERN = [[0, 44], [6, 52], [6, 34], [12, 46], [12, 28], [0, 0], [6, 58], [6, 26], [12, 40], [0, 0]];
const ROWS = Array.from({ length: 60 }, (_, index) => PATTERN[index % PATTERN.length]);

/** Grey bars that stand for code that is not shown. They fill the space that is left. */
export function CodeBars() {
  return (
    <div aria-hidden="true" className="min-h-0 flex-1 overflow-hidden opacity-50">
      {ROWS.map(([indent, width], index) => (
        <div key={index} className="flex h-[26px] items-center pl-[60px]">
          <span style={{ marginLeft: `${indent}%`, width: `${width}%` }} className="h-1.5 rounded-full bg-dm-raised" />
        </div>
      ))}
    </div>
  );
}
