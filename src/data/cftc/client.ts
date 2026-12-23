// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * CFTC Commitments of Traders as a source (no key): who is net long or short a futures market, by trader
 * class, and how the position changed week on week. Positions are Tuesday snapshots, typically published
 * on Friday; a report is served only once that publication date is on or before the day asked about, so a
 * question dated in the past never reads a report it could not have seen.
 *
 * COT is published weekly, so answers are cached for as long as the cache already holds the latest report
 * the day asked about expects; a refresh that fails on the network serves what the cache has, rather than
 * dropping the signal. The cache lives as long as this client, which a run's tools share.
 */
import { z } from "zod";
import { message } from "../../contracts/index.js";
import { ANSWER_BYTES, REQUEST_MS } from "../../contracts/limits.js";
import { bounded } from "../bounded.js";
import type { Call, CommitmentsOfTraders, CotLead, CotReport, CotTrader } from "../capabilities.js";
import { DataError } from "../errors.js";

const SOURCE = "CFTC";
const BASE = "https://publicreporting.cftc.gov/resource";
const REPORT_DATE = "report_date_as_yyyy_mm_dd";
/** A Tuesday snapshot is typically published on Friday; reports are served this many days later. */
const RELEASE_LAG_DAYS = 3;
/** Rows one search asks for: enough that the longest window of one market stays inside it. */
const SEARCH_LIMIT = 500;
const MIN_WEEKS = 4;
const MAX_WEEKS = 260;
/** An answer with no report date is asked for again after this long; one with dates is governed by them. */
const EMPTY_CACHE_TTL_MS = 24 * 60 * 60 * 1000;
/** Queries whose rows are kept: a run reads a few markets, and each answer can hold 500 rows. */
const MAX_CACHED_QUERIES = 12;
const DEFAULT_MARKET = "E-MINI S&P 500";
/** The reports the recent net table shows. */
const RECENT_SHOWN = 6;
const DAY_MS = 24 * 60 * 60 * 1000;

/** One trader class in a report family: the fields its positions, changes and shares of interest are in. */
type TraderSpec = {
  label: string;
  long: string;
  short: string;
  changeLong: string;
  changeShort: string;
  pctLong: string;
  pctShort: string;
};

type Dataset = {
  id: string;
  label: string;
  /** The trader class the family reads as its signal. */
  lead: string;
  traders: readonly TraderSpec[];
};

/**
 * The report families, most specific first: a market's score is compared across them, so a tie keeps the
 * earlier family. The field names are the CFTC's own, one per column of its combined futures-and-options
 * reports.
 */
const DATASETS: readonly Dataset[] = [
  {
    id: "yw9f-hn96",
    label: "Traders in Financial Futures (combined)",
    lead: "Leveraged Funds",
    traders: [
      {
        label: "Dealer/Intermediary",
        long: "dealer_positions_long_all",
        short: "dealer_positions_short_all",
        changeLong: "change_in_dealer_long_all",
        changeShort: "change_in_dealer_short_all",
        pctLong: "pct_of_oi_dealer_long_all",
        pctShort: "pct_of_oi_dealer_short_all",
      },
      {
        label: "Asset Manager/Institutional",
        long: "asset_mgr_positions_long",
        short: "asset_mgr_positions_short",
        changeLong: "change_in_asset_mgr_long",
        changeShort: "change_in_asset_mgr_short",
        pctLong: "pct_of_oi_asset_mgr_long",
        pctShort: "pct_of_oi_asset_mgr_short",
      },
      {
        label: "Leveraged Funds",
        long: "lev_money_positions_long",
        short: "lev_money_positions_short",
        changeLong: "change_in_lev_money_long",
        changeShort: "change_in_lev_money_short",
        pctLong: "pct_of_oi_lev_money_long",
        pctShort: "pct_of_oi_lev_money_short",
      },
      {
        label: "Other Reportables",
        long: "other_rept_positions_long",
        short: "other_rept_positions_short",
        changeLong: "change_in_other_rept_long",
        changeShort: "change_in_other_rept_short",
        pctLong: "pct_of_oi_other_rept_long",
        pctShort: "pct_of_oi_other_rept_short",
      },
    ],
  },
  {
    id: "kh3c-gbw2",
    label: "Disaggregated (combined)",
    lead: "Managed Money",
    traders: [
      {
        label: "Producer/Merchant",
        long: "prod_merc_positions_long",
        short: "prod_merc_positions_short",
        changeLong: "change_in_prod_merc_long",
        changeShort: "change_in_prod_merc_short",
        pctLong: "pct_of_oi_prod_merc_long",
        pctShort: "pct_of_oi_prod_merc_short",
      },
      {
        label: "Swap Dealers",
        long: "swap_positions_long_all",
        short: "swap__positions_short_all",
        changeLong: "change_in_swap_long_all",
        changeShort: "change_in_swap_short_all",
        pctLong: "pct_of_oi_swap_long_all",
        pctShort: "pct_of_oi_swap_short_all",
      },
      {
        label: "Managed Money",
        long: "m_money_positions_long_all",
        short: "m_money_positions_short_all",
        changeLong: "change_in_m_money_long_all",
        changeShort: "change_in_m_money_short_all",
        pctLong: "pct_of_oi_m_money_long_all",
        pctShort: "pct_of_oi_m_money_short_all",
      },
      {
        label: "Other Reportables",
        long: "other_rept_positions_long",
        short: "other_rept_positions_short",
        changeLong: "change_in_other_rept_long",
        changeShort: "change_in_other_rept_short",
        pctLong: "pct_of_oi_other_rept_long",
        pctShort: "pct_of_oi_other_rept_short",
      },
    ],
  },
  {
    id: "jun7-fc8e",
    label: "Legacy (combined)",
    lead: "Non-Commercial",
    traders: [
      {
        label: "Commercial",
        long: "comm_positions_long_all",
        short: "comm_positions_short_all",
        changeLong: "change_in_comm_long_all",
        changeShort: "change_in_comm_short_all",
        pctLong: "pct_of_oi_comm_long_all",
        pctShort: "pct_of_oi_comm_short_all",
      },
      {
        label: "Non-Commercial",
        long: "noncomm_positions_long_all",
        short: "noncomm_positions_short_all",
        changeLong: "change_in_noncomm_long_all",
        changeShort: "change_in_noncomm_short_all",
        pctLong: "pct_of_oi_noncomm_long_all",
        pctShort: "pct_of_oi_noncomm_short_all",
      },
      {
        label: "Nonreportable",
        long: "nonrept_positions_long_all",
        short: "nonrept_positions_short_all",
        changeLong: "change_in_nonrept_long_all",
        changeShort: "change_in_nonrept_short_all",
        pctLong: "pct_of_oi_nonrept_long_all",
        pctShort: "pct_of_oi_nonrept_short_all",
      },
    ],
  },
];

/** Equity and commodity funds read a futures market; the futures market they track answers for them. */
const TICKER_PROXIES: Readonly<Record<string, string>> = {
  SPY: "E-MINI S&P 500",
  IVV: "E-MINI S&P 500",
  VOO: "E-MINI S&P 500",
  QQQ: "NASDAQ-100 STOCK INDEX",
  TQQQ: "NASDAQ-100 STOCK INDEX",
  SQQQ: "NASDAQ-100 STOCK INDEX",
  IWM: "RUSSELL 2000",
  GLD: "GOLD",
  SLV: "SILVER",
  USO: "CRUDE OIL",
  UUP: "U.S. DOLLAR INDEX",
  TLT: "10-YEAR U.S. TREASURY NOTE",
  BTC: "BITCOIN",
  BTCUSD: "BITCOIN",
  ETH: "ETHER",
  ETHUSD: "ETHER",
};

/** A row of a Socrata answer: the columns this client reads, as the source spells them. */
type Row = Record<string, unknown>;

const answerSchema = z.array(z.record(z.string(), z.unknown()));

/** The row's text, whether the source wrote it as text or as a number. */
function text(row: Row, key: string): string {
  const value = row[key];
  if (typeof value === "string") return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return "";
}

/** The row's number: empty, ".", or anything unreadable is no value. */
function num(row: Row, key: string): number | undefined {
  const value = row[key];
  if (typeof value === "number") return Number.isFinite(value) ? value : undefined;
  if (typeof value !== "string") return undefined;
  const written = value.trim();
  if (!written || written === ".") return undefined;
  const parsed = Number(written.replaceAll(",", ""));
  return Number.isFinite(parsed) ? parsed : undefined;
}

/** A day on the calendar, from a date or a date-time as the source writes it. */
function parseDay(value: string | undefined): Date | undefined {
  if (!value) return undefined;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value.trim());
  if (!match) return undefined;
  const [, year = "", month = "", day = ""] = match;
  const parsed = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  if (
    parsed.getUTCFullYear() !== Number(year) ||
    parsed.getUTCMonth() !== Number(month) - 1 ||
    parsed.getUTCDate() !== Number(day)
  )
    return undefined;
  return parsed;
}

function addDays(day: Date, days: number): Date {
  return new Date(day.getTime() + days * DAY_MS);
}

function isoDay(day: Date): string {
  return day.toISOString().slice(0, 10);
}

/** The day a report's row describes, or 0 when it has none. */
function reportDay(row: Row): number {
  return parseDay(text(row, REPORT_DATE))?.getTime() ?? 0;
}

/** Whether the report is likely public by `asOf`: its snapshot day plus the release lag. */
function releasedBy(asOf: Date, report: Date): boolean {
  return addDays(report, RELEASE_LAG_DAYS).getTime() <= asOf.getTime();
}

/**
 * The newest Tuesday snapshot expected to be public by `asOf`: the most recent Tuesday on or before the
 * day the release lag leaves.
 */
function expectedLatest(asOf: Date): Date {
  const cutoff = addDays(asOf, -RELEASE_LAG_DAYS);
  const daysSinceTuesday = (cutoff.getUTCDay() - 2 + 7) % 7;
  return addDays(cutoff, -daysSinceTuesday);
}

function latestReport(rows: readonly Row[]): Date | undefined {
  let latest: Date | undefined;
  for (const row of rows) {
    const day = parseDay(text(row, REPORT_DATE));
    if (day && (!latest || day.getTime() > latest.getTime())) latest = day;
  }
  return latest;
}

/**
 * Whether the cached rows already hold the latest report `asOf` expects; an answer without a report date
 * is fresh for a day.
 */
function fresh(rows: readonly Row[], fetchedAt: number, asOf: Date): boolean {
  const latest = latestReport(rows);
  if (latest) return latest.getTime() >= expectedLatest(asOf).getTime();
  return Date.now() - fetchedAt <= EMPTY_CACHE_TTL_MS;
}

/** How well a market name answers a query: an exact name first, then a prefix, then words it contains. */
function marketScore(market: string, query: string): number {
  const name = market.toLowerCase();
  const wanted = query.toLowerCase().trim();
  if (!wanted) return 0;
  let score = 0;
  if (name === wanted) score += 100;
  if (name.startsWith(wanted)) score += 25;
  if (name.includes(wanted)) score += 60;
  // A micro contract is a proxy for the full-size one only when it was asked for by that name.
  if (name.includes("micro") && !wanted.includes("micro")) score -= 6;
  const tokens = wanted.split(/[^a-z0-9]+/).filter((token) => token.length >= 2);
  if (tokens.length) {
    const matched = tokens.filter((token) => name.includes(token)).length;
    score += matched * 8;
    if (matched === tokens.length) score += 20;
  }
  return score;
}

function tickerLike(topic: string): boolean {
  return /^[A-Z][A-Z0-9.-]{0,9}$/.test(topic.trim().toUpperCase());
}

/** The queries to try, in order: the topic as given, then its futures proxy, then the default market. */
function candidateQueries(topic: string | undefined): string[] {
  const queries: string[] = [];
  const add = (value: string | undefined) => {
    const wanted = value?.trim();
    if (wanted && !queries.includes(wanted)) queries.push(wanted);
  };
  add(topic);
  if (topic && tickerLike(topic)) {
    add(TICKER_PROXIES[topic.trim().toUpperCase()]);
    add(DEFAULT_MARKET);
  }
  if (!queries.length) add(DEFAULT_MARKET);
  return queries;
}

type Match = {
  dataset: Dataset;
  query: string;
  market: string;
  score: number;
  /** Newest first, inside the window, and only reports released by the day asked about. */
  rows: Row[];
};

/**
 * The market a dataset's released rows answer the query with: the best score, a later report breaking a
 * tie, and no match when nothing scores above zero.
 */
function matchMarket(
  dataset: Dataset,
  rows: readonly Row[],
  query: string,
  asOf: Date,
  weeks: number,
): Match | undefined {
  const byMarket = new Map<string, Row[]>();
  for (const row of rows) {
    const day = parseDay(text(row, REPORT_DATE));
    if (!day || !releasedBy(asOf, day)) continue;
    const market = (text(row, "market_and_exchange_names") || text(row, "contract_market_name")).trim();
    if (!market) continue;
    const found = byMarket.get(market);
    if (found) found.push(row);
    else byMarket.set(market, [row]);
  }
  let best: Match | undefined;
  let bestLatest = 0;
  for (const [market, marketRows] of byMarket) {
    const ordered = [...marketRows].sort((a, b) => reportDay(b) - reportDay(a));
    const first = ordered[0];
    const latest = first ? parseDay(text(first, REPORT_DATE)) : undefined;
    if (!latest) continue;
    const score = marketScore(market, query);
    if (!best || score > best.score || (score === best.score && latest.getTime() > bestLatest)) {
      best = { dataset, query, market, score, rows: ordered.slice(0, weeks) };
      bestLatest = latest.getTime();
    }
  }
  return best && best.score > 0 ? best : undefined;
}

/** The classes' positions in the latest report, their weekly net change, and their share of interest. */
function tradersOf(match: Match): CotTrader[] {
  const latest = match.rows[0];
  if (!latest) return [];
  const previous = match.rows[1];
  const openInterest = num(latest, "open_interest_all");
  const traders: CotTrader[] = [];
  for (const spec of match.dataset.traders) {
    const long = num(latest, spec.long);
    const short = num(latest, spec.short);
    if (long === undefined && short === undefined) continue;
    const net = long === undefined || short === undefined ? null : long - short;

    // The change comes from the report before when both give the sides; otherwise from the source's own
    // change columns, which are read only when both exist.
    let netChange: number | null = null;
    if (previous && net !== null) {
      const previousLong = num(previous, spec.long);
      const previousShort = num(previous, spec.short);
      if (previousLong !== undefined && previousShort !== undefined)
        netChange = net - (previousLong - previousShort);
    }
    if (netChange === null) {
      const changeLong = num(latest, spec.changeLong);
      const changeShort = num(latest, spec.changeShort);
      if (changeLong !== undefined && changeShort !== undefined) netChange = changeLong - changeShort;
    }

    let pctLong = num(latest, spec.pctLong) ?? null;
    let pctShort = num(latest, spec.pctShort) ?? null;
    if (openInterest !== undefined && openInterest > 0) {
      if (pctLong === null && long !== undefined) pctLong = (long / openInterest) * 100;
      if (pctShort === null && short !== undefined) pctShort = (short / openInterest) * 100;
    }
    traders.push({
      label: spec.label,
      long: long ?? null,
      short: short ?? null,
      net,
      netChange,
      pctLong,
      pctShort,
    });
  }
  return traders;
}

/** What the family's lead class says: its side, its weekly change, and where its net sits in the window. */
function leadOf(match: Match): CotLead | null {
  const spec = match.dataset.traders.find((trader) => trader.label === match.dataset.lead);
  if (!spec) return null;
  const series: number[] = [];
  for (const row of [...match.rows].reverse()) {
    const long = num(row, spec.long);
    const short = num(row, spec.short);
    if (long !== undefined && short !== undefined) series.push(long - short);
  }
  const latest = series.at(-1);
  const previous = series.at(-2);
  if (latest === undefined || previous === undefined) return null;
  // The share of the window at or below the latest net: how crowded the position is in its own history.
  const percentile = (series.filter((value) => value <= latest).length / series.length) * 100;
  return {
    label: spec.label,
    net: latest,
    netChange: latest - previous,
    percentile,
    window: series.length,
    side: latest > 0 ? "net long" : latest < 0 ? "net short" : "flat",
    crowding: percentile >= 80 ? "crowded long" : percentile <= 20 ? "crowded short" : "middle",
  };
}

/** The lead class's net in the latest released reports, newest first. */
function recentOf(match: Match): CotReport[] {
  const spec = match.dataset.traders.find((trader) => trader.label === match.dataset.lead);
  if (!spec) return [];
  const reports: CotReport[] = [];
  for (const row of match.rows.slice(0, RECENT_SHOWN)) {
    const day = parseDay(text(row, REPORT_DATE));
    const long = num(row, spec.long);
    const short = num(row, spec.short);
    if (!day || long === undefined || short === undefined) continue;
    reports.push({ reportDate: isoDay(day), net: long - short });
  }
  return reports;
}

function readMatch(match: Match, asOf: Date): CommitmentsOfTraders {
  const latest = match.rows[0];
  const latestDay = latest ? parseDay(text(latest, REPORT_DATE)) : undefined;
  if (!latest || !latestDay)
    throw new DataError("unavailable", "CFTC's answer held no usable report date.", { source: SOURCE });
  return {
    market: match.market,
    dataset: match.dataset.label,
    lead: match.dataset.lead,
    query: match.query,
    latestReportDate: isoDay(latestDay),
    releaseDate: isoDay(addDays(latestDay, RELEASE_LAG_DAYS)),
    asOf: isoDay(asOf),
    reports: match.rows.length,
    openInterest: num(latest, "open_interest_all") ?? null,
    openInterestChange: num(latest, "change_in_open_interest_all") ?? null,
    traders: tradersOf(match),
    leadSignal: leadOf(match),
    recent: recentOf(match),
  };
}

/** Kinds after which the cache's rows are served: the source could not answer, but it answered before. */
const FALL_BACK: ReadonlySet<string> = new Set(["unavailable", "rate_limited"]);

export class CftcClient {
  private readonly cache = new Map<string, { rows: Row[]; fetchedAt: number }>();

  constructor(private readonly fetchImpl: typeof globalThis.fetch = fetch) {}

  async commitments(
    topic: string | undefined,
    { weeks, asOf: on }: { weeks: number; asOf: string },
    call: Call = {},
  ): Promise<CommitmentsOfTraders> {
    const asOf = parseDay(on);
    if (!asOf) throw new DataError("invalid", `"${on}" is not a date as YYYY-MM-DD.`, { source: SOURCE });
    const window = Math.max(MIN_WEEKS, Math.min(Math.trunc(weeks), MAX_WEEKS));
    const queries = candidateQueries(topic);

    let best: Match | undefined;
    let failure: DataError | undefined;
    for (const query of queries) {
      for (const dataset of DATASETS) {
        let rows: Row[];
        try {
          rows = await this.rowsFor(dataset, query, asOf, call.signal);
        } catch (error) {
          if (call.signal?.aborted) throw error;
          if (!(error instanceof DataError)) throw error;
          failure = error;
          continue;
        }
        const match = matchMarket(dataset, rows, query, asOf, window);
        if (match && (!best || match.score > best.score)) best = match;
      }
      // The first query with a credible match is the read: a proxy is not asked once the market named is found.
      if (best) break;
    }

    if (!best) {
      if (failure) throw failure;
      const tried = queries.map((query) => `"${query}"`).join(", ");
      throw new DataError(
        "no_data",
        `No released CFTC Commitments of Traders market matched ${tried} as of ${isoDay(asOf)}. Use a futures ` +
          "market name such as E-MINI S&P 500, NASDAQ-100, 10-YEAR U.S. TREASURY NOTE, CRUDE OIL, GOLD or BITCOIN, " +
          "or a fund whose futures proxy is read (SPY, QQQ, IWM, GLD, TLT, USO, UUP, BTC).",
        { source: SOURCE },
      );
    }
    const answer = readMatch(best, asOf);
    return topic && best.query !== topic ? { ...answer, fallbackFrom: topic } : answer;
  }

  /** The dataset's rows for a query, from the cache while it holds the latest report expected, else fetched. */
  private async rowsFor(dataset: Dataset, query: string, asOf: Date, signal?: AbortSignal): Promise<Row[]> {
    const key = `${dataset.id}\n${query.trim().toLowerCase()}`;
    const cached = this.cache.get(key);
    if (cached && fresh(cached.rows, cached.fetchedAt, asOf)) return cached.rows;
    try {
      const rows = await this.request(dataset, query, signal);
      // Newest first: a refreshed query moves to the end, and the least recently fetched is dropped.
      this.cache.delete(key);
      this.cache.set(key, { rows, fetchedAt: Date.now() });
      while (this.cache.size > MAX_CACHED_QUERIES) {
        const oldest = this.cache.keys().next().value;
        if (oldest === undefined) break;
        this.cache.delete(oldest);
      }
      return rows;
    } catch (error) {
      // A failure of the source or its transport, not of the request: what the cache has still describes the
      // market, and is better than no read at all.
      if (cached && error instanceof DataError && FALL_BACK.has(error.kind)) return cached.rows;
      throw error;
    }
  }

  private async request(dataset: Dataset, query: string, signal?: AbortSignal): Promise<Row[]> {
    const params = new URLSearchParams({
      $q: query,
      $order: `${REPORT_DATE} DESC`,
      $limit: String(SEARCH_LIMIT),
    });
    let response: Response;
    try {
      response = await this.fetchImpl(`${BASE}/${dataset.id}.json?${params}`, {
        signal: AbortSignal.any([AbortSignal.timeout(REQUEST_MS.cftc), ...(signal ? [signal] : [])]),
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new DataError("unavailable", "CFTC's Commitments of Traders service could not be reached.", {
        source: SOURCE,
      });
    }
    if (response.status === 429) {
      throw new DataError("rate_limited", "CFTC is limiting requests.", { source: SOURCE, status: 429 });
    }
    if (!response.ok) {
      throw new DataError("unavailable", `CFTC answered ${response.status}.`, {
        source: SOURCE,
        status: response.status,
      });
    }
    const body = await bounded(
      response,
      ANSWER_BYTES,
      () =>
        new DataError("unavailable", message("data.answerTooLong", { source: SOURCE, bytes: ANSWER_BYTES }), {
          source: SOURCE,
        }),
    )
      .json()
      .catch((error: unknown) => {
        if (error instanceof DataError) throw error;
        return undefined;
      });
    const parsed = answerSchema.safeParse(body);
    if (!parsed.success) {
      throw new DataError("unavailable", "CFTC answered in a form this client does not read.", {
        source: SOURCE,
      });
    }
    return parsed.data;
  }
}
