// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  filesUsed, findSource, foundBy, githubLink, lineLabel, linesToHighlight, matchText, numberLines, parseCitation, pieceTitle, symbolName,
} from "../src/lib/sources.ts";

function chunk(start, end, code, sources = ["dense"], file = "src/app.py") {
  return { file, start_line: start, end_line: end, code, sources };
}

function numbers(item) {
  return numberLines(item).map((line) => line.number);
}

test("plain code is numbered from the first line of the chunk", () => {
  assert.deepEqual(numbers(chunk(10, 12, "a\nb\nc")), [10, 11, 12]);
});

test("numbering continues after an inner definition stored as its own chunk", () => {
  const code = "class A:\n    x = 1\n    ... [lines 40-62: A.run, indexed separately]\n    y = 2";
  assert.deepEqual(numbers(chunk(38, 63, code)), [38, 39, null, 63]);
});

test("two inner definitions in a row both move the number", () => {
  const code = "a\n... [lines 2-5: f, indexed separately]\n... [lines 6-9: nested code, indexed separately]\nb";
  assert.deepEqual(numbers(chunk(1, 10, code)), [1, null, null, 10]);
});

test("a gap in an agent chunk ends the numbering", () => {
  assert.deepEqual(numbers(chunk(5, 90, "a\nb\n...\nc\nd", ["agent"])), [5, 6, null, null, null]);
});

test("the lines after a gap in a call-graph chunk are counted back from its end", () => {
  assert.deepEqual(numbers(chunk(5, 90, "a\nb\n...\nc\nd", ["callgraph"])), [5, 6, null, 89, 90]);
  assert.deepEqual(numbers(chunk(5, 90, "a\n...\nb\n...\nc", ["callgraph", "caller"])), [5, null, null, null, 90]);
  assert.deepEqual(numbers(chunk(5, 6, "a\nb", ["callgraph"])), [5, 6]);
});

test("an ellipsis that belongs to the code keeps its number", () => {
  assert.deepEqual(numbers(chunk(1, 3, "a\n...\nb")), [1, 2, 3]);
  assert.deepEqual(numbers(chunk(1, 3, "def f():\n    ...\nb", ["agent"])), [1, 2, 3]);
});

test("lines past the end of the chunk have no number", () => {
  assert.deepEqual(numbers(chunk(1, 2, "class A:\n    x = 1\n# Methods:\n#   run")), [1, 2, null, null]);
});

test("only a citation of a part of the chunk is highlighted", () => {
  const item = chunk(10, 40, "");
  assert.deepEqual(linesToHighlight(item, { start: 12, end: 15 }), { start: 12, end: 15 });
  assert.equal(linesToHighlight(item, { start: 10, end: 40 }), null);
  assert.equal(linesToHighlight(item, null), null);
});

test("citations are read with and without the repo name", () => {
  const expected = { path: "src/app.py", lines: { start: 10, end: 45 } };
  assert.deepEqual(parseCitation("src/app.py:10-45"), expected);
  assert.deepEqual(parseCitation("flask | src/app.py:10-45"), expected);
  assert.equal(parseCitation("not a citation"), null);
});

test("a citation with one line is the same as a range of one line", () => {
  assert.deepEqual(parseCitation("src/app.py:693"), { path: "src/app.py", lines: { start: 693, end: 693 } });
  assert.deepEqual(parseCitation("flask | src/app.py:693"), { path: "src/app.py", lines: { start: 693, end: 693 } });
});

test("a piece is titled with its file name when it has no useful name", () => {
  assert.equal(pieceTitle("run", "src/app.py"), "run");
  assert.equal(pieceTitle("Box.size", "src/app.py"), "Box.size");
  assert.equal(pieceTitle("<module>", "src/app.py"), "app.py");
  assert.equal(pieceTitle("L1-60", "src/app.py"), "app.py");
  assert.equal(pieceTitle("", "src/app.py"), "app.py");
  assert.equal(pieceTitle("L1", "src/app.py"), "L1");
});

test("a citation finds the smallest source that holds its lines", () => {
  const contexts = [chunk(1, 100, ""), chunk(40, 60, ""), chunk(40, 60, "", ["dense"], "src/other.py")];
  const find = (path, start, end) => findSource(contexts, { path, lines: { start, end } });
  assert.equal(find("src/app.py", 45, 50), 1);
  assert.equal(find("src/app.py", 30, 50), 0);
  assert.equal(find("app.py", 5, 9), 0);
  assert.equal(find("src/other.py", 41, 42), 2);
  assert.equal(find("src/app.py", 200, 210), -1);
  assert.equal(find("missing.py", 1, 2), -1);
});

test("the way a source was found is told in plain words", () => {
  assert.equal(foundBy(["dense", "symbol"]), "Named in the question");
  assert.equal(foundBy(["agent"]), "Found by the agent");
  assert.equal(foundBy(["stitched"]), "Linked by a call");
  assert.equal(foundBy(["callgraph"]), "Linked by a call");
  assert.equal(foundBy(["dense", "bm25"]), "Found by search");
  assert.equal(foundBy([]), "Found by search");
});

test("the line under an answer uses plain words", () => {
  assert.equal(matchText("High"), "Strong match with the code");
  assert.equal(matchText("Medium"), "Fair match with the code");
  assert.equal(matchText("Low"), "Weak match with the code");
  assert.equal(filesUsed([chunk(1, 2, ""), chunk(5, 9, "")]), "1 file used");
  assert.equal(filesUsed([chunk(1, 2, ""), chunk(5, 9, "", [], "b.py")]), "2 files used");
  assert.equal(symbolName({ symbol: "Graph.run:10-60" }), "Graph.run");
});

test("the GitHub link points to the lines at the indexed commit", () => {
  const lines = { start: 10, end: 45 };
  const expected = "https://github.com/psf/requests/blob/abc123/src/app.py#L10-L45";
  assert.equal(githubLink("https://github.com/psf/requests", "abc123", "src/app.py", lines), expected);
  assert.equal(githubLink("https://github.com/psf/requests.git", "abc123", "src/app.py", lines), expected);
  assert.equal(githubLink("https://github.com/psf/requests/", "abc123", "src/app.py", lines), expected);
});

test("the GitHub link handles single lines, special characters and a missing commit", () => {
  const url = "https://github.com/a/b";
  assert.equal(githubLink(url, "c", "x.py", { start: 7, end: 7 }), "https://github.com/a/b/blob/c/x.py#L7");
  assert.equal(
    githubLink(url, "c", "app/[id]/my page.tsx", { start: 1, end: 2 }),
    "https://github.com/a/b/blob/c/app/%5Bid%5D/my%20page.tsx#L1-L2",
  );
  assert.equal(githubLink(url, null, "x.py", { start: 1, end: 2 }), null);
  assert.equal(lineLabel(7, 7), "7");
  assert.equal(lineLabel(7, 9), "7-9");
});
