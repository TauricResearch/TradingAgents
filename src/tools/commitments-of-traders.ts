// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * CFTC Commitments of Traders: who is net long or short a futures market, by trader class, how the position
 * changed week on week, and how crowded it is in its own history. A positioning read, not a timing signal.
 */
import { z } from "zod";
import { type Clock, message, systemClock } from "../contracts/index.js";
import type { Positioning } from "../data/capabilities.js";
import { referenceTo } from "./references.js";
import { defineTool } from "./tool.js";
import { oneLine, provenanceOf, roomIn, shownOf } from "./tool-text.js";

const TRADER = z.object({
  label: z.string(),
  long: z.number().nullable(),
  short: z.number().nullable(),
  net: z.number().nullable(),
  netChange: z.number().nullable(),
  pctLong: z.number().nullable(),
  pctShort: z.number().nullable(),
});
const LEAD = z.object({
  label: z.string(),
  net: z.number(),
  netChange: z.number(),
  percentile: z.number(),
  window: z.number().int(),
  side: z.enum(["net long", "net short", "flat"]),
  crowding: z.enum(["crowded long", "crowded short", "middle"]),
});
const REPORT = z.object({ reportDate: z.string(), net: z.number() });
const OUT = z.object({
  market: z.string(),
  dataset: z.string(),
  lead: z.string(),
  query: z.string(),
  fallbackFrom: z.string().optional(),
  latestReportDate: z.string(),
  releaseDate: z.string(),
  asOf: z.string(),
  reports: z.number().int(),
  openInterest: z.number().nullable(),
  openInterestChange: z.number().nullable(),
  traders: z.array(TRADER),
  leadSignal: LEAD.nullable(),
  recent: z.array(REPORT),
});

/** A whole number with separators; no value stays words, so a column of figures still reads. */
function whole(value: number | null): string {
  if (value === null) return "no value";
  const rounded = Math.round(value);
  return (rounded === 0 ? 0 : rounded).toLocaleString("en-US");
}

/** A whole number with its sign, for a change: "+1,500", "-500", "0". */
function signed(value: number | null): string {
  if (value === null) return "no value";
  const rounded = Math.round(value);
  const size = (rounded === 0 ? 0 : Math.abs(rounded)).toLocaleString("en-US");
  return rounded > 0 ? `+${size}` : rounded < 0 ? `-${size}` : "0";
}

/** A share of open interest, in percent with one decimal. */
function percent(value: number | null): string {
  if (value === null) return "no value";
  return `${value.toFixed(1)}%`;
}

/** "1st", "2nd", "3rd", "11th", ..., "100th". */
function ordinal(value: number): string {
  const rounded = Math.round(value);
  const rest = rounded % 100;
  const suffix =
    rest >= 11 && rest <= 13
      ? "th"
      : rounded % 10 === 1
        ? "st"
        : rounded % 10 === 2
          ? "nd"
          : rounded % 10 === 3
            ? "rd"
            : "th";
  return `${rounded}${suffix}`;
}

export function commitmentsOfTradersTool(positioning: Positioning, now: Clock = systemClock) {
  return defineTool({
    name: "commitments_of_traders",
    description:
      "CFTC Commitments of Traders positioning for a futures market (no key): net long and short by trader class " +
      "(dealers, asset managers, leveraged funds, managed money), the weekly change, and how crowded the lead class " +
      "is in its own history. Positions are Tuesday snapshots, released Friday; the read covers the reports public " +
      'by the question\'s date. Name a futures market ("E-MINI S&P 500", "NASDAQ-100", "CRUDE OIL", "GOLD", ' +
      '"10-YEAR U.S. TREASURY NOTE", "BITCOIN"), or a fund whose futures proxy is read (SPY, QQQ, IWM, GLD, TLT, USO).',
    kind: "data",
    parallelSafe: true,
    input: z.object({
      topic: z
        .string()
        .trim()
        .min(2)
        .max(100)
        .optional()
        .describe(
          'A futures market or a fund with a futures proxy, such as "E-MINI S&P 500", "CRUDE OIL" or "SPY"',
        ),
      weeks: z
        .number()
        .int()
        .min(4)
        .max(260)
        .default(26)
        .describe("Trailing released weekly reports to read (26 covers half a year)"),
    }),
    output: OUT,
    async run({ topic, weeks }, { signal }) {
      const at = now();
      const asOf = at.toISOString().slice(0, 10);
      const sourced = await positioning.commitments(topic, { weeks, asOf }, { signal });
      const answer = sourced.data;
      return {
        payload: answer,
        provenance: provenanceOf(sourced, { subject: answer.market, as_of: answer.latestReportDate }),
        summary: message("tool.commitments", {
          market: oneLine(answer.market),
          through: answer.latestReportDate,
        }),
      };
    },
    render(answer, { id, room }) {
      const head = [
        `${oneLine(answer.market)}: CFTC Commitments of Traders, ${oneLine(answer.dataset)}.`,
        `Latest released report: the Tuesday snapshot of ${answer.latestReportDate}, likely public ` +
          `${answer.releaseDate}; the last ${answer.reports} released weekly reports through ${answer.asOf}.`,
      ];
      if (answer.openInterest !== null) {
        const change =
          answer.openInterestChange !== null ? ` (${signed(answer.openInterestChange)} this week)` : "";
        head.push(`Open interest: ${whole(answer.openInterest)} contracts${change}.`);
      }
      if (answer.fallbackFrom !== undefined) {
        head.push(
          `Query fallback used: "${oneLine(answer.query)}" for the requested "${oneLine(answer.fallbackFrom)}".`,
        );
      }

      const traderRows = answer.traders.map(
        (trader) =>
          `- ${oneLine(trader.label)}: long ${whole(trader.long)}, short ${whole(trader.short)}, ` +
          `net ${signed(trader.net)}, ${signed(trader.netChange)} this week, ` +
          `${percent(trader.pctLong)} of open interest long and ${percent(trader.pctShort)} short`,
      );
      const lead = answer.leadSignal;
      const leadLines = lead
        ? [
            "",
            `${oneLine(lead.label)} are ${lead.side} ${whole(Math.abs(lead.net))} contracts ` +
              `(${signed(lead.netChange)} this week), around the ${ordinal(lead.percentile)} percentile of the last ` +
              `${lead.window} released reports (${
                lead.crowding === "middle" ? "middle of its recent range" : lead.crowding
              }).`,
          ]
        : [];
      const tail = [
        "",
        "Positioning is a crowding input, not a timing signal by itself: read it beside trend, macro and event catalysts.",
        "Release timing uses the standard Tuesday plus 3 days lag; holiday weeks can shift the official schedule.",
      ];
      const recentHead = answer.recent.length
        ? ["", `Recent ${oneLine(answer.lead)} net, newest first:`]
        : [];
      const recentRows = answer.recent.map((report) => `- ${report.reportDate}: ${signed(report.net)}`);
      const roomForRecent = roomIn(room, head, traderRows, leadLines, recentHead, tail);
      const recent = shownOf(recentRows, roomForRecent, id ? referenceTo(id, "recent") : undefined);
      return [
        ...head,
        "",
        "Trader class: long, short, net, change this week, share of open interest:",
        ...traderRows,
        ...leadLines,
        ...(recentHead.length ? [...recentHead, ...recent] : []),
        ...tail,
      ];
    },
  });
}
