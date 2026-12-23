// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Candlestick patterns of daily bars, found by TA-Lib: its candlestick functions, read through its
 * function catalogue, so which patterns there are, their names and what a sign means come from the
 * library. A pattern describes the candles only: TA-Lib does not check the trend that a reversal or a
 * continuation is read against.
 */
import { FuncFlags, Functions, OutputFlags } from "ta-lib/js/abstract";

/** Bars with a price in every field, oldest first. */
export type Candles = { open: number[]; high: number[]; low: number[]; close: number[] };

/**
 * A pattern on the session its last candle completes it. A shape TA-Lib makes no call on (a doji, a
 * spinning top) reads neutral. `weak` is TA-Lib's lesser form (an engulfing body that shares an end with
 * the one before).
 */
export type Hit = {
  date: string;
  reading: "bullish" | "bearish" | "neutral";
  weak?: true;
};

export type Pattern = {
  /** TA-Lib's function, such as CDLENGULFING. */
  function: string;
  label: string;
  /** Newest first. */
  hits: Hit[];
  /** The sessions that confirmed an earlier hit, newest first, for a pattern TA-Lib confirms (a hikkake). */
  confirmed?: string[];
};

/** Each function takes the open, high, low and close alone, and writes one value a bar: 0 for no pattern. */
const FUNCTIONS = Functions.all().filter((info) => info.hasFlags(FuncFlags.CANDLESTICK));

/** How many patterns are looked for. */
export const PATTERN_COUNT = FUNCTIONS.length;

/** Sessions before every pattern can be told: the candles it spans and those their sizes are judged against. */
export const PATTERN_NEEDS = Math.max(...FUNCTIONS.map((info) => info.newCall().lookback())) + 1;

/** The patterns that occur from session `from` on, the rarest first. */
export function patternsOf(dates: readonly string[], candles: Candles, from: number): Pattern[] {
  const out = new Int32Array(dates.length);
  return FUNCTIONS.flatMap((info) => {
    const { begIdx, count } = info.newCall().setPriceInput(0, candles).setOutput(0, out).call();
    const called = ((info.outputs[0]?.flags ?? 0) & OutputFlags.PATTERN_BULL_BEAR) !== 0;
    const hits: Hit[] = [];
    const confirmed: string[] = [];
    for (let k = count - 1; k >= 0 && begIdx + k >= from; k--) {
      const value = out[k] as number;
      if (value === 0) continue;
      const date = dates[begIdx + k] as string;
      const level = Math.abs(value);
      if (level > 100) {
        confirmed.push(date);
        continue;
      }
      hits.push({
        date,
        reading: !called ? "neutral" : value > 0 ? "bullish" : "bearish",
        ...(level < 100 ? { weak: true as const } : {}),
      });
    }
    if (!hits.length) return [];
    return [{ function: info.name, label: info.hint, hits, ...(confirmed.length ? { confirmed } : {}) }];
  }).sort((a, b) => a.hits.length - b.hits.length);
}
