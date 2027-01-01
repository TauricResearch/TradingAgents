import { expect, test } from "bun:test";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { MEMORY_DIR } from "../src/config/index.js";
import type { Event } from "../src/contracts/index.js";
import { Memory } from "../src/engine/memory.js";
import { readLog } from "../src/store/index.js";

test("a turn keeps the latest decision for each instrument and can recall both", async () => {
  const dir = await mkdtemp(join(tmpdir(), "turn-memory-"));
  try {
    const memory = new Memory(dir, {
      client: {
        model: "test",
        stream() {
          throw new Error("Unexpected model call");
        },
      },
      clock: () => new Date("2026-12-10T15:00:00Z"),
    });
    const events: Event[] = [];
    const turn = memory.turnTools({ session: "s", turn: "t1", emit: (event) => events.push(event) });
    const context = { signal: new AbortController().signal };
    const call = (name: string, args: unknown) => {
      const tool = turn.tools.find((t) => t.name === name);
      if (!tool) throw new Error(name);
      return tool.run(tool.input.parse(args), context);
    };
    const record = (instrument: string, rating: string) =>
      call("record_decision", {
        instrument,
        rating,
        horizon: "12 months",
        thesis: "A test of a staged decision.",
      });
    await record("AAPL", "Hold");
    await record("MSFT", "Sell");
    await record("aapl", "Buy");
    expect(events).toHaveLength(0);

    await turn.commit();
    const log = join(dir, MEMORY_DIR, "decisions.jsonl");
    const rows = await readLog(log);
    expect(rows).toHaveLength(2);
    const expected = [
      { id: "s.t1.AAPL", instrument: "AAPL", rating: "Buy" },
      { id: "s.t1.MSFT", instrument: "MSFT", rating: "Sell" },
    ];
    expect(rows).toEqual(expected.map((decision) => expect.objectContaining(decision)));

    await turn.commit();
    expect(await readLog(log)).toEqual(rows);
    expect(events).toEqual([
      { type: "memory.written", kind: "decision" },
      { type: "memory.written", kind: "decision" },
    ]);
    for (const { instrument, rating } of expected) {
      const reply = await call("recall_memory", { instrument });
      expect(reply).toMatchObject({ text: expect.stringContaining(`${rating}, horizon`) });
    }
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
