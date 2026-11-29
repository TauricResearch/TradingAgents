// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/// <reference types="bun" />

import { describe, expect, test } from "bun:test";
import type { Tokens } from "marked";
import { lexAnswer } from "./lex.js";
import { transcriptMarkdown } from "./transcript-export.js";

describe("transcript code fences", () => {
  for (const text of [
    "~~~text\npartial",
    "````markdown\npartial",
    "```text\npartial",
    "````markdown\n```\npartial",
    "```markdown\n~~~\npartial",
    "```markdown\n```text\npartial",
    "~~~",
  ]) {
    test(`keeps the next question outside an interrupted block: ${JSON.stringify(text)}`, () => {
      const exported = transcriptMarkdown([
        { id: "answer", kind: "message", text, gap: 0 },
        { id: "next", kind: "question", text: "Next question", gap: 0 },
      ]);
      const tokens = lexAnswer(exported);
      const headings = tokens.filter((token): token is Tokens.Heading => token.type === "heading");
      expect(headings.map((token) => token.text)).toEqual(["› Next question"]);
      const code = tokens.find((token): token is Tokens.Code => token.type === "code");
      expect(code?.text).toBe(text.split("\n").slice(1).join("\n"));
    });
  }

  for (const text of [
    "~~~text\ncomplete\n~~~",
    "````markdown\n```\ncomplete\n````",
    "```text\ncomplete\n````",
    "Plain answer",
  ]) {
    test(`preserves a complete answer: ${JSON.stringify(text)}`, () => {
      expect(transcriptMarkdown([{ id: "answer", kind: "message", text, gap: 0 }])).toBe(`${text}\n`);
    });
  }
});
