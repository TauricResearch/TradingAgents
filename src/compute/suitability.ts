// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Which investor styles a stock currently fits, scored from evidence a research turn already recorded.
 * No model is called, no extra data is fetched, and a missing figure is left out rather than guessed.
 * The result describes the stock, not the reader's own circumstances.
 */

/** A recorded tool result, as the evidence store keeps it. */
export type SuitabilityEvidence = {
  tool: string;
  payload?: unknown;
  label?: string;
};

type Side = "above" | "below";

type Facts = {
  symbol: string;
  marketCap?: number;
  pe?: number;
  profitMargin?: number;
  operatingMargin?: number;
  roe?: number;
  revenueGrowth?: number;
  earningsGrowth?: number;
  debtToEquity?: number;
  currentRatio?: number;
  dividendYield?: number;
  payoutRatio?: number;
  beta?: number;
  volatilityPct?: number;
  maxDrawdownPct?: number;
  drawdownRecovered?: boolean;
  return3mPct?: number;
  rsi?: number;
  priceVsSma50?: Side;
  priceVsSma200?: Side;
  sma50VsSma200?: Side;
  consistency?: number;
  risingDays?: number;
  accumulatedChange?: number;
  volRatio?: number;
  compsCheapPct?: number;
  dcfVsMarketCapPct?: number;
  tools: string[];
};

type Verdict = { label: string; reasons: string[] };

export type Suitability = {
  symbol: string;
  fits: Verdict[];
  lessSuitable: Verdict[];
  used: string[];
  missing: string[];
};

const BENCHMARKS = new Set(["SPY", "QQQ", "IWM", "DIA", "VTI", "VOO", "IVV"]);
const COMPANY_TOOLS = new Set([
  "profile",
  "estimates",
  "statements",
  "comps",
  "dcf",
  "technicals",
  "filings",
]);
const PRICE_TOOLS = new Set(["quote", "price_history", "returns_risk", "beta", "technicals"]);
const COVERAGE = ["profile", "returns_risk", "beta", "technicals", "price_history", "comps", "dcf"] as const;

/** The suitability section for `records`, or undefined when the turn is not one stock with enough figures. */
export function suitabilityMarkdown(records: readonly SuitabilityEvidence[]): string | undefined {
  const scored = suitabilityOf(records);
  return scored ? renderSuitability(scored) : undefined;
}

/** `answer` with the suitability section after it, when the evidence supports one. */
export function withSuitability(answer: string, records: readonly SuitabilityEvidence[]): string {
  const section = suitabilityMarkdown(records);
  const text = answer.trim();
  return section ? `${text}\n\n${section}` : text;
}

/** Score investor-style fit from evidence already recorded; undefined when it should not be shown. */
export function suitabilityOf(records: readonly SuitabilityEvidence[]): Suitability | undefined {
  const facts = factsOf(records);
  if (!facts) return undefined;
  const fits: Verdict[] = [];
  const lessSuitable: Verdict[] = [];
  for (const verdict of [
    capitalPreservation(facts),
    income(facts),
    quality(facts),
    value(facts),
    growth(facts),
    momentum(facts),
    speculative(facts),
  ]) {
    if (verdict?.fit === true) fits.push({ label: verdict.label, reasons: verdict.reasons });
    if (verdict?.fit === false) lessSuitable.push({ label: verdict.label, reasons: verdict.reasons });
  }
  if (!fits.length && !lessSuitable.length) return undefined;
  const used = COVERAGE.filter((tool) => facts.tools.includes(tool));
  const missing = COVERAGE.filter((tool) => !facts.tools.includes(tool));
  return { symbol: facts.symbol, fits, lessSuitable, used: [...used], missing: [...missing] };
}

function renderSuitability(scored: Suitability): string {
  const lines = [
    "## Investor suitability",
    "",
    "This section is computed from the figures already gathered in this research. It is not personal advice.",
  ];
  if (scored.fits.length) {
    lines.push("", "**Fits best**");
    for (const fit of scored.fits) lines.push(`- ${fit.label}: ${fit.reasons.join(", ")}`);
  }
  if (scored.lessSuitable.length) {
    lines.push("", "**Less suitable**");
    for (const fit of scored.lessSuitable) lines.push(`- ${fit.label}: ${fit.reasons.join(", ")}`);
  }
  const coverage = scored.used.length ? scored.used.join(", ") : "none";
  const missing = scored.missing.length ? scored.missing.join(", ") : "none";
  lines.push("", `**Coverage:** ${coverage}. Missing: ${missing}.`);
  return lines.join("\n");
}

function factsOf(records: readonly SuitabilityEvidence[]): Facts | undefined {
  const symbol = subjectOf(records);
  if (!symbol) return undefined;
  const facts: Facts = { symbol, tools: [] };
  const tools = new Set<string>();
  for (const record of records) {
    if (record.payload === undefined) continue;
    tools.add(record.tool);
    readRecord(facts, record, symbol);
  }
  facts.tools = [...tools];
  const usable =
    facts.volatilityPct !== undefined ||
    facts.marketCap !== undefined ||
    facts.pe !== undefined ||
    facts.dividendYield !== undefined ||
    facts.risingDays !== undefined ||
    facts.priceVsSma50 !== undefined ||
    facts.beta !== undefined;
  return usable ? facts : undefined;
}

/** One company, allowing a benchmark series beside it; several companies are left unclassified. */
function subjectOf(records: readonly SuitabilityEvidence[]): string | undefined {
  const companies = new Set<string>();
  const prices = new Set<string>();
  for (const record of records) {
    if (record.payload === undefined) continue;
    for (const symbol of symbolsOf(record)) {
      if (COMPANY_TOOLS.has(record.tool)) companies.add(symbol);
      if (PRICE_TOOLS.has(record.tool) || COMPANY_TOOLS.has(record.tool)) prices.add(symbol);
    }
  }
  if (companies.size === 1) return [...companies][0];
  if (companies.size > 1) return undefined;
  const stocks = [...prices].filter((symbol) => !BENCHMARKS.has(symbol));
  return stocks.length === 1 ? stocks[0] : undefined;
}

function symbolsOf(record: SuitabilityEvidence): string[] {
  const payload = asRecord(record.payload);
  if (!payload) return [];
  const found: string[] = [];
  const add = (value: unknown) => {
    const symbol = asSymbol(value);
    if (symbol) found.push(symbol);
  };
  add(payload.symbol);
  if (record.tool === "quote" && Array.isArray(payload.quotes)) {
    for (const quote of payload.quotes) add(asRecord(quote)?.symbol);
  }
  if (record.tool === "returns_risk" && Array.isArray(payload.results)) {
    for (const result of payload.results) add(asRecord(result)?.label);
  }
  if (record.tool === "beta") {
    add(payload.benchmark);
    if (Array.isArray(payload.results)) {
      for (const result of payload.results) add(asRecord(result)?.asset);
    }
  }
  return found;
}

function readRecord(facts: Facts, record: SuitabilityEvidence, symbol: string): void {
  const payload = asRecord(record.payload);
  if (!payload) return;
  switch (record.tool) {
    case "profile":
      if (asSymbol(payload.symbol) === symbol) readProfile(facts, asRecord(payload.facts) ?? payload);
      break;
    case "quote":
      readQuote(facts, payload, symbol);
      break;
    case "returns_risk":
      readRisk(facts, payload, symbol);
      break;
    case "beta":
      readBeta(facts, payload, symbol);
      break;
    case "technicals":
      if (asSymbol(payload.symbol) === symbol) readTechnicals(facts, payload);
      break;
    case "price_history":
      if (asSymbol(payload.symbol) === symbol) readBars(facts, payload);
      break;
    case "comps":
      if (asSymbol(payload.symbol) === symbol) readComps(facts, payload);
      break;
    case "dcf":
      readDcf(facts, payload);
      break;
  }
}

function readProfile(facts: Facts, raw: Record<string, unknown>): void {
  set(facts, "marketCap", num(raw.market_cap));
  set(facts, "pe", num(raw.pe_ratio));
  set(facts, "profitMargin", num(raw.profit_margin));
  set(facts, "operatingMargin", num(raw.operating_margin));
  set(facts, "roe", num(raw.return_on_equity));
  set(facts, "revenueGrowth", num(raw.revenue_growth));
  set(facts, "earningsGrowth", num(raw.earnings_growth));
  set(facts, "debtToEquity", num(raw.debt_to_equity));
  set(facts, "currentRatio", num(raw.current_ratio));
  set(facts, "dividendYield", num(raw.dividend_yield));
  set(facts, "payoutRatio", num(raw.payout_ratio));
  if (facts.beta === undefined) set(facts, "beta", num(raw.beta));
}

function readQuote(facts: Facts, payload: Record<string, unknown>, symbol: string): void {
  if (!Array.isArray(payload.quotes)) return;
  const quote = payload.quotes.map(asRecord).find((row) => asSymbol(row?.symbol) === symbol);
  if (quote && facts.marketCap === undefined) set(facts, "marketCap", num(quote.market_cap));
}

function readRisk(facts: Facts, payload: Record<string, unknown>, symbol: string): void {
  if (!Array.isArray(payload.results)) return;
  const row = payload.results
    .map(asRecord)
    .find((result) => matches(result?.label, symbol) && !result?.error);
  if (!row) return;
  set(facts, "volatilityPct", num(row.volatility_pct));
  const drawdown = asRecord(row.max_drawdown);
  const depth = num(drawdown?.depth_pct);
  // returns_risk stores depth as a negative percent of the peak; scoring uses the drop as a positive size.
  set(facts, "maxDrawdownPct", depth === undefined ? undefined : Math.abs(depth));
  if (drawdown) facts.drawdownRecovered = typeof drawdown.recovered === "string";
  if (Array.isArray(row.windows)) {
    const window = row.windows.map(asRecord).find((item) => item?.window === "3 months");
    set(facts, "return3mPct", num(window?.return_pct));
  }
}

function readBeta(facts: Facts, payload: Record<string, unknown>, symbol: string): void {
  if (!Array.isArray(payload.results)) return;
  const row = payload.results
    .map(asRecord)
    .find((result) => matches(result?.asset, symbol) && !result?.error);
  if (row) set(facts, "beta", num(row.beta));
}

function readTechnicals(facts: Facts, payload: Record<string, unknown>): void {
  set(facts, "rsi", num(payload.rsi));
  set(facts, "priceVsSma50", side(payload.price_vs_sma50));
  set(facts, "priceVsSma200", side(payload.price_vs_sma200));
  set(facts, "sma50VsSma200", side(payload.sma50_vs_sma200));
}

function readBars(facts: Facts, payload: Record<string, unknown>): void {
  if (payload.quoted_as === "rate" || !Array.isArray(payload.closes)) return;
  const closes = payload.closes.filter((value): value is number => typeof value === "number" && value > 0);
  if (closes.length < 3) return;
  const changes = closes.slice(1).map((close, i) => (close / (closes[i] as number) - 1) * 100);
  const streak = streakOf(changes);
  facts.risingDays = streak.days;
  facts.accumulatedChange = streak.accumulated;
  const recent = changes.slice(-10);
  if (recent.length >= 2) facts.consistency = 1 / (1 + stdev(recent));
  if (Array.isArray(payload.volumes)) {
    const volumes = payload.volumes.filter(
      (value): value is number => typeof value === "number" && value > 0,
    );
    if (volumes.length >= 11) {
      const last = volumes.at(-1) as number;
      const baseline = median(volumes.slice(-11, -1));
      if (baseline > 0) facts.volRatio = last / baseline;
    }
  }
}

function readComps(facts: Facts, payload: Record<string, unknown>): void {
  if (!Array.isArray(payload.rows)) return;
  const implied = payload.rows
    .map(asRecord)
    .map((row) => num(row?.implied_change_pct))
    .filter((value): value is number => value !== undefined);
  if (implied.length) facts.compsCheapPct = implied.reduce((sum, value) => sum + value, 0) / implied.length;
}

function readDcf(facts: Facts, payload: Record<string, unknown>): void {
  const dcf = asRecord(payload.dcf) ?? payload;
  set(facts, "dcfVsMarketCapPct", num(dcf.vs_market_cap_pct));
}

function capitalPreservation(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  const reasons: string[] = [];
  const against: string[] = [];
  let score = 0;
  let seen = 0;
  if (facts.volatilityPct !== undefined) {
    seen++;
    if (facts.volatilityPct <= 22) {
      score++;
      reasons.push(`1y volatility ${pct(facts.volatilityPct)}`);
    } else if (facts.volatilityPct >= 35) {
      score--;
      against.push(`1y volatility ${pct(facts.volatilityPct)}`);
    }
  }
  if (facts.maxDrawdownPct !== undefined) {
    seen++;
    if (facts.maxDrawdownPct <= 20) {
      score++;
      reasons.push(`max drawdown ${pct(facts.maxDrawdownPct)}`);
    } else if (facts.maxDrawdownPct >= 35) {
      score--;
      against.push(`max drawdown ${pct(facts.maxDrawdownPct)}`);
    }
  }
  if (facts.beta !== undefined) {
    seen++;
    if (facts.beta <= 0.9) {
      score++;
      reasons.push(`beta ${facts.beta.toFixed(2)}`);
    } else if (facts.beta >= 1.3) {
      score--;
      against.push(`beta ${facts.beta.toFixed(2)}`);
    }
  }
  if (facts.debtToEquity !== undefined) {
    seen++;
    if (facts.debtToEquity <= 0.8) {
      score++;
      reasons.push(`debt/equity ${facts.debtToEquity.toFixed(2)}`);
    } else if (facts.debtToEquity >= 2) {
      score--;
      against.push(`debt/equity ${facts.debtToEquity.toFixed(2)}`);
    }
  }
  if (facts.currentRatio !== undefined) {
    seen++;
    if (facts.currentRatio >= 1.2) {
      score++;
      reasons.push(`current ratio ${facts.currentRatio.toFixed(2)}`);
    }
  }
  if (facts.consistency !== undefined) {
    seen++;
    if (facts.consistency >= 0.7) {
      score++;
      reasons.push(`consistency ${facts.consistency.toFixed(2)}`);
    }
  }
  return verdict("Capital preservation", seen, score, reasons, against, 2);
}

function income(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  if (facts.dividendYield === undefined) return undefined;
  const reasons = [`dividend yield ${pct(facts.dividendYield * 100)}`];
  if (facts.payoutRatio !== undefined) reasons.push(`payout ${pct(facts.payoutRatio * 100)}`);
  if (facts.dividendYield < 0.005) {
    return { label: "Income", fit: false, reasons: ["no meaningful dividend"] };
  }
  const payoutOk = facts.payoutRatio === undefined || (facts.payoutRatio > 0 && facts.payoutRatio <= 0.8);
  const fit = facts.dividendYield >= 0.02 && payoutOk;
  return { label: "Income", fit, reasons: reasons.slice(0, 2) };
}

function quality(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  const reasons: string[] = [];
  const against: string[] = [];
  let score = 0;
  let seen = 0;
  if (facts.roe !== undefined) {
    seen++;
    if (facts.roe >= 0.15) {
      score++;
      reasons.push(`ROE ${pct(facts.roe * 100)}`);
    } else if (facts.roe < 0.08) {
      score--;
      against.push(`ROE ${pct(facts.roe * 100)}`);
    }
  }
  if (facts.operatingMargin !== undefined) {
    seen++;
    if (facts.operatingMargin >= 0.15) {
      score++;
      reasons.push(`operating margin ${pct(facts.operatingMargin * 100)}`);
    } else if (facts.operatingMargin < 0.05) {
      score--;
      against.push(`operating margin ${pct(facts.operatingMargin * 100)}`);
    }
  }
  if (facts.profitMargin !== undefined) {
    seen++;
    if (facts.profitMargin >= 0.1) score++;
    else if (facts.profitMargin < 0) {
      score--;
      against.push(`profit margin ${pct(facts.profitMargin * 100)}`);
    }
  }
  if (facts.debtToEquity !== undefined) {
    seen++;
    if (facts.debtToEquity <= 1) {
      score++;
      reasons.push(`debt/equity ${facts.debtToEquity.toFixed(2)}`);
    } else if (facts.debtToEquity >= 2) {
      score--;
      against.push(`debt/equity ${facts.debtToEquity.toFixed(2)}`);
    }
  }
  if (facts.marketCap !== undefined) {
    seen++;
    if (facts.marketCap >= 10e9) score++;
    else if (facts.marketCap < 2e9) {
      score--;
      against.push("small market cap");
    }
  }
  if (facts.revenueGrowth !== undefined) {
    seen++;
    if (facts.revenueGrowth >= 0) score++;
    else {
      score--;
      against.push(`revenue growth ${pct(facts.revenueGrowth * 100)}`);
    }
  }
  return verdict("Quality compounder", seen, score, reasons, against, 3);
}

function value(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  const reasons: string[] = [];
  const against: string[] = [];
  let score = 0;
  let seen = 0;
  if (facts.pe !== undefined && facts.pe > 0) {
    seen++;
    if (facts.pe <= 18) {
      score++;
      reasons.push(`P/E ${facts.pe.toFixed(1)}`);
    } else if (facts.pe >= 35) {
      score--;
      against.push(`P/E ${facts.pe.toFixed(1)}`);
    }
  }
  if (facts.compsCheapPct !== undefined) {
    seen++;
    if (facts.compsCheapPct >= 10) {
      score++;
      reasons.push(`about ${pct(facts.compsCheapPct)} below peers`);
    } else if (facts.compsCheapPct <= -10) {
      score--;
      against.push(`about ${pct(-facts.compsCheapPct)} above peers`);
    }
  }
  if (facts.dcfVsMarketCapPct !== undefined) {
    seen++;
    if (facts.dcfVsMarketCapPct >= 15) {
      score++;
      reasons.push(`DCF ${pct(facts.dcfVsMarketCapPct)} vs market cap`);
    } else if (facts.dcfVsMarketCapPct <= -15) {
      score--;
      against.push(`DCF ${pct(facts.dcfVsMarketCapPct)} vs market cap`);
    }
  }
  return verdict("Value", seen, score, reasons, against, 1);
}

function growth(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  const reasons: string[] = [];
  const against: string[] = [];
  let score = 0;
  let seen = 0;
  if (facts.revenueGrowth !== undefined) {
    seen++;
    if (facts.revenueGrowth >= 0.12) {
      score++;
      reasons.push(`revenue growth ${pct(facts.revenueGrowth * 100)}`);
    } else if (facts.revenueGrowth < 0) {
      score--;
      against.push(`revenue growth ${pct(facts.revenueGrowth * 100)}`);
    }
  }
  if (facts.earningsGrowth !== undefined) {
    seen++;
    if (facts.earningsGrowth >= 0.15) {
      score++;
      reasons.push(`earnings growth ${pct(facts.earningsGrowth * 100)}`);
    } else if (facts.earningsGrowth < 0) {
      score--;
      against.push(`earnings growth ${pct(facts.earningsGrowth * 100)}`);
    }
  }
  if (!seen) return undefined;
  if (facts.profitMargin !== undefined && facts.profitMargin < 0) {
    return { label: "Growth", fit: false, reasons: ["unprofitable on the latest margin"] };
  }
  return verdict("Growth", seen, score, reasons, against, 1);
}

function momentum(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  const reasons: string[] = [];
  const against: string[] = [];
  let score = 0;
  let seen = 0;
  if (facts.priceVsSma50 !== undefined && facts.priceVsSma200 !== undefined) {
    seen++;
    if (facts.priceVsSma50 === "above" && facts.priceVsSma200 === "above") {
      score++;
      reasons.push("price above SMA 50 and SMA 200");
    } else if (facts.priceVsSma50 === "below" && facts.priceVsSma200 === "below") {
      score--;
      against.push("price below SMA 50 and SMA 200");
    }
  }
  if (facts.risingDays !== undefined) {
    seen++;
    if (facts.risingDays >= 3) {
      score++;
      reasons.push(`${facts.risingDays} rising days`);
    } else if (facts.risingDays <= -2) {
      score--;
      against.push(`${Math.abs(facts.risingDays)} falling days`);
    }
  }
  if (facts.return3mPct !== undefined) {
    seen++;
    if (facts.return3mPct >= 5) {
      score++;
      reasons.push(`3-month return ${signed(facts.return3mPct)}`);
    } else if (facts.return3mPct <= -5) {
      score--;
      against.push(`3-month return ${signed(facts.return3mPct)}`);
    }
  }
  if (facts.sma50VsSma200 !== undefined) {
    seen++;
    if (facts.sma50VsSma200 === "above") score++;
    else {
      score--;
      against.push("SMA 50 below SMA 200");
    }
  }
  return verdict("Momentum / tactical", seen, score, reasons, against, 2);
}

function speculative(facts: Facts): (Verdict & { fit: boolean }) | undefined {
  const reasons: string[] = [];
  let hits = 0;
  let seen = 0;
  if (facts.volatilityPct !== undefined) {
    seen++;
    if (facts.volatilityPct >= 40) {
      hits++;
      reasons.push(`1y volatility ${pct(facts.volatilityPct)}`);
    }
  }
  if (facts.maxDrawdownPct !== undefined) {
    seen++;
    if (facts.maxDrawdownPct >= 35) {
      hits++;
      reasons.push(`max drawdown ${pct(facts.maxDrawdownPct)}`);
    } else if (facts.drawdownRecovered === false && facts.maxDrawdownPct >= 25) {
      hits++;
      reasons.push("drawdown not recovered");
    }
  }
  if (facts.beta !== undefined) {
    seen++;
    if (facts.beta >= 1.5) {
      hits++;
      reasons.push(`beta ${facts.beta.toFixed(2)}`);
    }
  }
  if (facts.marketCap !== undefined) {
    seen++;
    if (facts.marketCap < 2e9) {
      hits++;
      reasons.push("small market cap");
    }
  }
  if (facts.debtToEquity !== undefined) {
    seen++;
    if (facts.debtToEquity >= 2) {
      hits++;
      reasons.push(`debt/equity ${facts.debtToEquity.toFixed(2)}`);
    }
  }
  if (facts.accumulatedChange !== undefined) {
    seen++;
    if (Math.abs(facts.accumulatedChange) >= 30) {
      hits++;
      reasons.push(`streak move ${signed(facts.accumulatedChange)}`);
    }
  }
  if (facts.volRatio !== undefined) {
    seen++;
    if (facts.volRatio >= 2) {
      hits++;
      reasons.push(`volume ${facts.volRatio.toFixed(1)}× recent median`);
    }
  }
  if (!seen) return undefined;
  if (hits >= 2) return { label: "Speculative", fit: true, reasons: reasons.slice(0, 2) };
  if (
    hits === 0 &&
    facts.volatilityPct !== undefined &&
    facts.volatilityPct <= 25 &&
    (facts.maxDrawdownPct === undefined || facts.maxDrawdownPct <= 25)
  ) {
    return {
      label: "Speculative",
      fit: false,
      reasons: [
        `1y volatility ${pct(facts.volatilityPct)}`,
        ...(facts.maxDrawdownPct !== undefined ? [`max drawdown ${pct(facts.maxDrawdownPct)}`] : []),
      ].slice(0, 2),
    };
  }
  return undefined;
}

function verdict(
  label: string,
  seen: number,
  score: number,
  reasons: string[],
  against: string[],
  need: number,
): (Verdict & { fit: boolean }) | undefined {
  if (seen < need) return undefined;
  if (score >= need && reasons.length) return { label, fit: true, reasons: reasons.slice(0, 2) };
  if (score <= -1) {
    return {
      label,
      fit: false,
      reasons: against.length ? against.slice(0, 2) : ["the available figures do not support this style"],
    };
  }
  return undefined;
}

/** Sign-resetting streak of daily percent changes, oldest first, as Stocker counts rising days. */
function streakOf(changes: readonly number[]): { days: number; accumulated: number } {
  let days = 0;
  let accumulated = 0;
  for (const change of changes) {
    if (change > 0) {
      days = days < 0 ? 1 : days + 1;
      accumulated = days === 1 ? change : accumulated + change;
    } else if (change < 0) {
      days = days > 0 ? -1 : days - 1;
      accumulated = days === -1 ? change : accumulated + change;
    }
  }
  return { days, accumulated };
}

function stdev(values: readonly number[]): number {
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length;
  const variance = values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / (values.length - 1);
  return Math.sqrt(variance);
}

function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2
    ? (sorted[mid] as number)
    : ((sorted[mid - 1] as number) + (sorted[mid] as number)) / 2;
}

function asRecord(value: unknown): Record<string, unknown> | undefined {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;
}

function asSymbol(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  const symbol = value.trim().toUpperCase();
  return /^[A-Z][A-Z0-9.-]{0,14}$/.test(symbol) ? symbol : undefined;
}

function matches(value: unknown, symbol: string): boolean {
  const label = typeof value === "string" ? value.trim().toUpperCase() : "";
  return label === symbol || label.startsWith(`${symbol} `) || label.startsWith(`${symbol},`);
}

function num(value: unknown): number | undefined {
  return typeof value === "number" && Number.isFinite(value) ? value : undefined;
}

function side(value: unknown): Side | undefined {
  return value === "above" || value === "below" ? value : undefined;
}

function set<K extends keyof Facts>(facts: Facts, key: K, value: Facts[K] | undefined): void {
  if (value !== undefined) facts[key] = value;
}

function pct(value: number): string {
  return `${Number(value.toFixed(1))}%`;
}

function signed(value: number): string {
  const text = pct(Math.abs(value));
  return value > 0 ? `+${text}` : value < 0 ? `-${text}` : text;
}
