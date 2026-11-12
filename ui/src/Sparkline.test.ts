import { toData } from "./Sparkline";

test("toData sorts, dedupes (later wins) and drops bad points", () => {
  const out = toData("2026-11-06", [
    ["10:00", 22], ["09:15", 21], ["10:00", 23], ["xx:yy", 5], ["09:30", null as unknown as number], ["11:00", NaN],
  ]);
  expect(out.map((p) => p.value)).toEqual([21, 23]);
  expect(out[0].time).toBeLessThan(out[1].time as number);
});
