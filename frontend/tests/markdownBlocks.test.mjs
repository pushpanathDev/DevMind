// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { parseBlocks } from "../src/lib/markdownBlocks.ts";

test("text, code and rules become blocks", () => {
  const blocks = parseBlocks("## Title\n\nOne line.\n```python\nx = 1\n\ny = 2\n```\n---");
  assert.deepEqual(blocks, [
    { type: "heading", level: 2, text: "Title" },
    { type: "paragraph", text: "One line." },
    { type: "code", code: "x = 1\n\ny = 2" },
    { type: "rule" },
  ]);
});

test("a code block that is still streaming is shown as code", () => {
  assert.deepEqual(parseBlocks("```python\nx = 1"), [{ type: "code", code: "x = 1" }]);
});

test("lists keep their depth and their first number", () => {
  assert.deepEqual(parseBlocks("- a\n  - b"), [
    { type: "list", ordered: false, start: 1, items: [{ text: "a", depth: 0 }, { text: "b", depth: 1 }] },
  ]);
  assert.equal(parseBlocks("3. c\n4. d")[0].start, 3);
});

test("a table keeps escaped bars inside a cell", () => {
  const [table] = parseBlocks("| a | b |\n|:---|---:|\n| x \\| y | 1 |");
  assert.deepEqual(table.header, ["a", "b"]);
  assert.deepEqual(table.align, ["left", "right"]);
  assert.deepEqual(table.rows, [["x | y", "1"]]);
});

test("lines that start with > become one quote", () => {
  assert.deepEqual(parseBlocks("> **Note**\n>\n> - a\nafter"), [
    {
      type: "quote",
      blocks: [
        { type: "paragraph", text: "**Note**" },
        { type: "list", ordered: false, start: 1, items: [{ text: "a", depth: 0 }] },
      ],
    },
    { type: "paragraph", text: "after" },
  ]);
});

test("<br> is a line break, but not in code", () => {
  assert.deepEqual(parseBlocks("one<br>two <BR/> `a<br>b`"), [{ type: "paragraph", text: "one\ntwo\n`a<br>b`" }]);
  assert.deepEqual(parseBlocks("| a | b |\n|---|---|\n| x<br />y | 1 |")[0].rows, [["x\ny", "1"]]);
  assert.deepEqual(parseBlocks("```html\na<br>b\n```"), [{ type: "code", code: "a<br>b" }]);
  assert.deepEqual(parseBlocks("<br>"), []);
});
