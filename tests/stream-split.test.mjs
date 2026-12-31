// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { stableSplit } from "../dist/cli/stream-split.js";

test("a streamed list stays together even when a chunk ends partway through the next marker", () => {
  for (const delimiter of [".", ")"]) {
    const list = `9${delimiter} First\n\n1${delimiter} Second\n\n123456789${delimiter} Third`;
    // Once the first item reaches scrollback, the next one would restart at 1 instead of 10.
    for (let end = 1; end <= list.length; end++) {
      const prefix = list.slice(0, end);
      assert.equal(stableSplit(prefix), undefined, prefix);
    }
  }
});

test("a wrapped item and an item with its text on the following line continue the list", () => {
  const list = "9. First\ncontinued\n\n1.\n   Second\n\n1. Third";
  assert.deepEqual(stableSplit(`Intro\n\n${list}`), { head: "Intro", rest: list });
  assert.equal(stableSplit(list), undefined);
});

test("a number that cannot continue the list releases the previous block", () => {
  const head = "9. First";
  for (const rest of ["1.25 points", "1234567890", "42\n", "Next paragraph"]) {
    assert.deepEqual(stableSplit(`${head}\n\n${rest}`), { head, rest });
  }
  assert.deepEqual(stableSplit("Intro\n\n1"), { head: "Intro", rest: "1" });
});

test("list markers in code or before a new paragraph do not hold back later blocks", () => {
  for (const head of ["~~~\n9. Example\n~~~", "9. First\n\nA paragraph"]) {
    assert.deepEqual(stableSplit(`${head}\n\n1`), { head, rest: "1" });
  }
});
