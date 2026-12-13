import type { JobRequest, ResearchContext } from "../contracts/jobs.js";
import { equityInstrument } from "./service.js";

export function researchDate(context: ResearchContext | undefined, now = new Date()): Date | undefined {
  if (!context?.date) return undefined;
  const end = new Date(`${context.date}${context.market === "india" ? "T18:29:59.999Z" : "T23:59:59.999Z"}`);
  return new Date(Math.min(end.getTime(), now.getTime()));
}

export function researchQuestion(request: JobRequest): string {
  const context = request.research;
  if (!context) return request.question;
  const instrument = ["stock", "etf"].includes(context.asset)
    ? equityInstrument(context.instrument, context.market, context.exchange)
    : context.instrument;
  const instructions = {
    stock:
      "Use company fundamentals, valuation, price history and sourced risks appropriate to an operating company.",
    etf: "Assess benchmark exposure, price/NAV dates, tracking and liquidity using available observations. Preserve listing identity.",
    mutual_fund:
      "Treat the identifier as an AMFI scheme code or scheme name. Use NAV-based returns and fund-specific risks. Preserve scheme identity and identify undisclosed fees.",
    ipo: "Verify exchange listing status first. For an unlisted offering use the registered IPO disclosure and committee agents when available. Distinguish unofficial GMP from offer disclosures and preserve missing-data states.",
  };
  return [
    request.question,
    "",
    `The asset type is ${context.asset}, the market is ${context.market}, and the instrument is ${instrument}.`,
    context.date
      ? `Research as of ${context.date}. Use only observations available on or before that date. State historical coverage limitations.`
      : "Use the latest available dated observations.",
    `Focus on ${[...new Set(context.focus)].join(", ")}. Provide a ${context.detail} report.`,
    "These focus and detail preferences guide the research. Follow the configured execution limits.",
    instructions[context.asset],
  ].join("\n");
}
