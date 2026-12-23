// Run: npm test
import assert from "node:assert/strict";
import { test } from "node:test";

import { colorCode } from "../src/lib/codeColors.ts";

/** "keyword:def string:'a'" for one line; plain parts are left out. */
function marks(parts) {
  return parts.filter((part) => part.kind !== "plain").map((part) => `${part.kind}:${part.text}`);
}

test("keywords, strings and comments are found", () => {
  const [line] = colorCode(['    return name_of("def # x")  # done'], "python");
  assert.deepEqual(marks(line), ["keyword:return", 'string:"def # x"', "comment:# done"]);
  const [script] = colorCode(["const url = 'http://a'; // link"], "typescript");
  assert.deepEqual(marks(script), ["keyword:const", "string:'http://a'", "comment:// link"]);
});

test("a docstring and a block comment run over many lines", () => {
  const python = colorCode(['"""First', "if this", 'last."""', "if x:"], "python");
  assert.deepEqual(python.map(marks), [['comment:"""First'], ["comment:if this"], ['comment:last."""'], ["keyword:if"]]);
  assert.deepEqual(marks(colorCode(["x = '''One'''"], "python")[0]), ["comment:'''One'''"]);
  assert.deepEqual(marks(colorCode(["x = `one`"], "typescript")[0]), ["string:`one`"]);
  const script = colorCode(["a /* one", "two */ return"], "java");
  assert.deepEqual(script.map(marks), [["comment:/* one"], ["comment:two */", "keyword:return"]]);
});

test("no text is lost and unknown languages stay plain", () => {
  const code = ["x = {'a': 1}", "", "  redefine(def_) # don't"];
  for (const language of ["python", "typescript", "css", "yaml", "markdown"]) {
    const joined = colorCode(code, language).map((parts) => parts.map((part) => part.text).join(""));
    assert.deepEqual(joined, code);
  }
  assert.deepEqual(marks(colorCode(["if 'a'"], "markdown")[0]), []);
});
