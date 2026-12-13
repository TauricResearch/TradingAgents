import { z } from "zod";
import { sourceSchema } from "./citations.js";
import { isCalendarDate } from "./dates.js";

export const researchContext = z
  .object({
    instrument: z.string().trim().min(1).max(80),
    market: z.enum(["india", "global"]),
    exchange: z.enum(["XNSE", "XBOM"]),
    asset: z.enum(["stock", "etf", "mutual_fund", "ipo"]),
    date: z.string().refine(isCalendarDate, "Enter a valid calendar date").optional(),
    focus: z
      .array(z.enum(["market", "news", "fundamentals", "social"]))
      .min(1)
      .max(4),
    detail: z.enum(["brief", "standard", "detailed"]),
  })
  .strict()
  .refine(
    (value) => value.market === "india" || ["stock", "etf"].includes(value.asset),
    "This asset's structured research is available for India",
  );
export type ResearchContext = z.output<typeof researchContext>;

export const jobRequest = z
  .object({
    question: z.string().trim().min(1).max(12000),
    idempotencyKey: z.string().min(1).max(100),
    session: z.uuid().optional(),
    research: researchContext.optional(),
  })
  .strict();
export type JobRequest = z.output<typeof jobRequest>;
export const jobStatus = z.enum([
  "queued",
  "running",
  "completed",
  "capped",
  "failed",
  "cancelled",
  "interrupted",
]);
export const researchJob = z.object({
  id: z.uuid(),
  request: jobRequest,
  status: jobStatus,
  session: z.string().nullable(),
  turn: z.string().nullable(),
  created: z.string(),
  updated: z.string(),
  revision: z.number().int().nonnegative(),
  answer: z.string(),
  sources: z.array(sourceSchema).default([]),
  error: z.string().nullable(),
  saved: z.boolean(),
  notices: z.array(z.string()),
  events: z.array(z.object({ sequence: z.number().int().positive(), type: z.string(), text: z.string() })),
});
export type ResearchJob = z.output<typeof researchJob>;
export const activeJob = (job: Pick<ResearchJob, "status">) =>
  job.status === "queued" || job.status === "running";

export type SavedSessionSummary = {
  id: string;
  title: string;
  created: string;
  updated: string;
  turns: number;
};
export type SavedSessionPage = { sessions: SavedSessionSummary[]; nextOffset: number | null };
export type SavedSessionTranscript = {
  id: string;
  pendingTurn: boolean;
  messages: Array<{
    turn: string | null;
    sequence: number;
    role: "user" | "assistant" | "status";
    text: string;
    at: string;
    sources: z.output<typeof sourceSchema>[];
    partial?: boolean;
  }>;
};
