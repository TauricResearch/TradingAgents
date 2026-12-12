// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import { expect, test } from "bun:test";
import { emptyTranscript, reduceTranscript } from "../src/cli/transcript-state.js";
import type { EventEnvelope, Source } from "../src/contracts/index.js";
import type { Turn, TurnOutcome } from "../src/engine/index.js";
import { runHeadless } from "../src/headless/run.js";

const source: Source = { n: 1, id: "e1", tool: "calc", label: "4 / 2", source: "computed" };
const usage = { inputTokens: 10, outputTokens: 10 };

function completed(missingCitations?: string[]): EventEnvelope {
  return {
    v: 1,
    seq: 1,
    ts: "2026-12-10T00:00:00Z",
    session: "test-session",
    turn: "t1",
    event: {
      type: "turn.completed",
      answer: missingCitations?.length
        ? `The ratio is 2 [e1]. Another claim [${missingCitations.join(", ")}].`
        : "The ratio is 2 [e1].",
      sources: [source],
      ...(missingCitations ? { missingCitations } : {}),
      usage,
      durationMs: 1,
    },
  };
}

function engine(envelope: EventEnvelope) {
  if (envelope.event.type !== "turn.completed") throw new Error("expected completed turn");
  const outcome: TurnOutcome = {
    status: "completed",
    answer: envelope.event.answer,
    usage,
    durationMs: 1,
    messages: [],
    runs: [],
    history: { added: [] },
    evidence: [],
  };
  return {
    ask(): Turn {
      return {
        id: "t1",
        events: (async function* () {
          yield envelope;
        })(),
        outcome: Promise.resolve(outcome),
        cancel() {},
      };
    },
  };
}

function sink() {
  let text = "";
  return {
    get text() {
      return text;
    },
    write(value: string, done?: () => void) {
      text += value;
      done?.();
    },
  };
}

function notices(envelope: EventEnvelope) {
  return reduceTranscript(emptyTranscript, envelope).done.filter((block) => block.kind === "notice");
}

test("answer output warns about missing citations without altering stdout or successful exit", async () => {
  const out = sink();
  const err = sink();
  const result = await runHeadless(engine(completed(["e42", "e89"])), "question", {
    out,
    err,
    format: "answer",
  });
  expect(result.code).toBe(0);
  expect(out.text).toBe("The ratio is 2 [1]. Another claim.\n\nSources:\n[1] calc 4 / 2 (computed)\n");
  expect(err.text).toContain("The answer cites results that do not exist: e42, e89.");
});

test("the terminal transcript warns after the answer when citations are missing", () => {
  const state = reduceTranscript(emptyTranscript, completed(["e42"]));
  expect(state.done.map((block) => block.kind)).toEqual(["message", "sources", "notice", "turnEnd"]);
  expect(notices(completed(["e42"]))).toMatchObject([
    { level: "warn", text: "The answer cites results that do not exist: e42." },
  ]);
});

test("ordinary answers do not show a citation warning", async () => {
  for (const missing of [undefined, []]) {
    const envelope = completed(missing);
    const out = sink();
    const err = sink();
    await runHeadless(engine(envelope), "question", { out, err, format: "answer" });
    expect(err.text).not.toContain("cites results that do not exist");
    expect(notices(envelope)).toEqual([]);
  }
});

test("JSONL preserves the original event and does not add a text warning", async () => {
  const envelope = completed(["e42"]);
  const out = sink();
  const err = sink();
  const result = await runHeadless(engine(envelope), "question", { out, err, format: "jsonl" });
  expect(result.code).toBe(0);
  expect(JSON.parse(out.text)).toEqual(envelope);
  expect(err.text).toBe("");
});
