// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/** Candlestick patterns of one instrument's daily bars, from a price_history result referenced whole. */
import { z } from "zod";
import { type Hit, PATTERN_COUNT, PATTERN_NEEDS, type Pattern, patternsOf } from "../compute/candlesticks.js";
import { CANDLESTICKS } from "../contracts/limits.js";
import { BARS } from "./price-history.js";
import { referenceTo } from "./references.js";
import { basisNotes, fromBars, labelOf } from "./series.js";
import { defineTool, ToolRefusalError, wholeResult } from "./tool.js";
import { isoDate, roomIn, shownOf } from "./tool-text.js";

export function candlesticksTool() {
  return defineTool({
    name: "candlesticks",
    description:
      `Candlestick patterns of one instrument from a daily price_history result referenced whole (${referenceTo("e7")}): ` +
      "those TA-Lib finds (engulfing, hammer, doji, morning star, three white soldiers and others), each with the sessions " +
      "it completed on, how many of the sessions looked at that is, and TA-Lib's bullish or bearish reading. The " +
      "candles alone are read, not the trend before them: set a pattern against the trend from `indicators`.",
    kind: "compute",
    parallelSafe: true,
    input: z.object({
      series: wholeResult("A price_history result of daily bars"),
      from: isoDate.optional().describe("The first date to list patterns from; earlier bars are still read"),
    }),
    output: z.object({
      symbol: z.string(),
      /** The first session patterns are listed from, the last, and how many sessions that is. */
      from: z.string(),
      to: z.string(),
      sessions: z.number().int(),
      notes: z.array(z.string()),
      /** How many patterns were looked for. */
      looked_for: z.number().int(),
      /** The patterns found, the rarest first. */
      patterns: z.array(z.custom<Pattern>((v) => !!v && typeof v === "object" && "hits" in v)),
    }),
    label: ({ series }) => labelOf(series),
    async run({ series, from }) {
      const parsed = BARS.safeParse(series);
      if (!parsed.success) {
        const interval = (series as { interval?: unknown } | null)?.interval;
        throw new ToolRefusalError(
          interval === "1h" || interval === "15m"
            ? "candlestick patterns are read from daily bars: ask price_history for daily bars"
            : `candlesticks reads a price_history result of daily bars referenced whole (${referenceTo("e7")})`,
        );
      }
      const bars = parsed.data;
      if (bars.quoted_as === "rate") {
        throw new ToolRefusalError(`${bars.symbol} is quoted as a rate, not a price: it has no candles`);
      }
      // Sessions without a close are left out with their date, as the other compute tools do.
      const kept = bars.closes.flatMap((close, i) => (close === null ? [] : [i]));
      const column = (values: readonly (number | null)[]) => kept.map((i) => values[i] ?? null);
      const [open, high, low, close] = [bars.opens, bars.highs, bars.lows, bars.closes].map(column) as [
        (number | null)[],
        (number | null)[],
        (number | null)[],
        (number | null)[],
      ];
      const partial = kept.filter((_, k) => open[k] === null || high[k] === null || low[k] === null).length;
      if (partial) {
        throw new ToolRefusalError(
          `candlesticks needs the open, high and low of every session; the source does not give them for ${partial} of ${kept.length}`,
        );
      }
      if (kept.length < PATTERN_NEEDS) {
        throw new ToolRefusalError(
          `candlesticks needs ${PATTERN_NEEDS} sessions; ${bars.symbol} has ${kept.length}: ask price_history for a longer period`,
        );
      }
      // A fund's net asset value, say: one price a day, which would read as a doji every session.
      const onePrice = high.map((value, k) => value === low[k]);
      if (onePrice.every(Boolean)) {
        throw new ToolRefusalError(`${bars.symbol} has one price a session, so it has no candles`);
      }
      const dates = kept.map((i) => bars.dates[i] as string);
      const to = dates.at(-1) as string;
      if (from && from > to) throw new ToolRefusalError(`from ${from} is after the last session, ${to}`);
      const asked = from ? dates.findIndex((date) => date >= from) : 0;
      const start = Math.max(asked, PATTERN_NEEDS - 1);
      const patterns = patternsOf(
        dates,
        { open, high, low, close } as { [Field in "open" | "high" | "low" | "close"]: number[] },
        start,
      );
      const flat = onePrice.slice(start).filter(Boolean).length;
      const prepared = fromBars(bars);
      return {
        payload: {
          symbol: bars.symbol,
          from: dates[start] as string,
          to,
          sessions: dates.length - start,
          notes: [
            ...(from && start > asked
              ? [`listed from ${dates[start]}: the patterns need the ${PATTERN_NEEDS - 1} sessions before it`]
              : []),
            ...(flat ? [`sessions with a single price, which reads as a doji: ${flat}`] : []),
            ...prepared.notes,
            ...basisNotes([prepared]),
          ],
          looked_for: PATTERN_COUNT,
          patterns,
        },
        provenance: { source: "computed", syncs: true, as_of: to },
        summary: `${bars.symbol}: ${patterns.length} of ${PATTERN_COUNT} candlestick patterns over ${dates.length - start} sessions`,
      };
    },
    render({ symbol, from, to, sessions, notes, looked_for, patterns }, { id, room }) {
      const last = patterns.flatMap(({ label, hits, confirmed }) => [
        ...(hits[0]?.date === to ? [`${label} ${inWords(hits[0])}`] : []),
        ...(confirmed?.[0] === to ? [`${label} confirmed`] : []),
      ]);
      const head = [
        `${symbol}: ${patterns.length} of TA-Lib's ${looked_for} candlestick patterns over ${sessions} sessions, ${from} to ${to}, the rarest first; a pattern that comes often says little`,
        `- on the last session, ${to}: ${last.join(", ") || "none"}`,
      ];
      const rows = patterns.map(({ label, hits, confirmed }) => {
        const listed = hits.slice(0, CANDLESTICKS.dates).map((hit) => `${hit.date} ${inWords(hit)}`);
        const count = `${hits.length} of ${sessions} sessions${hits.length > listed.length ? `, the most recent ${listed.length}` : ""}`;
        const last = confirmed ? `; last confirmed ${confirmed[0]}` : "";
        return `- ${label}: ${count}${listed.length ? `: ${listed.join(", ")}` : ""}${last}`;
      });
      const tail = [
        "- note: TA-Lib reads the candles alone; whether a reversal or continuation pattern follows the trend it needs is not checked",
        ...notes.map((note) => `- note: ${note}`),
      ];
      return [
        ...head,
        ...shownOf(rows, roomIn(room, head, tail), id ? referenceTo(id, "patterns") : undefined),
        ...tail,
      ];
    },
  });
}

/** Such as "bullish", or "bearish (weak)". */
const inWords = ({ reading, weak }: Hit) => (weak ? `${reading} (weak)` : reading);
