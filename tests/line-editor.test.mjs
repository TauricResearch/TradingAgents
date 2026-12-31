// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { editLine, editorRows, emptyLine, insertText } from "../dist/cli/line-editor.js";

test("the cursor stays at the end of a pasted line when the display composes an accent", () => {
  const line = insertText(emptyLine, "cafe\u0301");
  assert.deepEqual(editorRows("> ", line, 20, 2), [{ before: "> café", cursor: " ", after: "" }]);
  assert.deepEqual(editLine(line, "!", {}), { value: "cafe\u0301!", cursor: 6 });
});

test("moving left past a combining mark highlights its displayed character", () => {
  const line = editLine(insertText(emptyLine, "cafe\u0301"), "", { leftArrow: true });
  assert.deepEqual(editorRows("> ", line, 20, 2), [{ before: "> caf", cursor: "é", after: "" }]);
});

test("a wrapped cursor keeps the next emoji whole and counts previous lines in the original text", () => {
  const line = editLine(insertText(emptyLine, "e\u0301\nCafe\u0301😀"), "", { leftArrow: true });
  assert.deepEqual(editorRows("> ", line, 6, 1), [{ before: "  ", cursor: "😀", after: "" }]);
});

test("composed and decomposed Hangul put the cursor on the same following letter", () => {
  for (const prefix of ["한", "\u1112\u1161\u11AB"]) {
    const line = { value: `${prefix}AB`, cursor: prefix.length };
    assert.deepEqual(editorRows("> ", line, 20, 2), [{ before: "> 한", cursor: "A", after: "B" }]);
  }
});
