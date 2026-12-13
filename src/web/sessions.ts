import { z } from "zod";
import { numberCitations } from "../contracts/citations.js";
import { parseEnvelope } from "../contracts/events.js";
import type { SavedSessionPage, SavedSessionTranscript } from "../contracts/jobs.js";
import { SESSION_ID } from "../engine/engine.js";
import { fileOf, listSessions } from "../engine/session.js";
import { DamagedLogError, readLog } from "../store/index.js";
import { JobError } from "./jobs.js";

const pageQuery = z
  .object({
    offset: z.coerce.number().int().min(0).max(1000000).default(0),
    limit: z.coerce.number().int().min(1).max(100).default(25),
  })
  .strict();
const eventRow = z.object({ kind: z.literal("event"), envelope: z.unknown() });
const commitRow = z.object({ kind: z.literal("turn"), turn: z.string() });
export function savedSessions(home: string, clean: (text: string) => string) {
  return {
    async list(input: unknown, signal: AbortSignal): Promise<SavedSessionPage> {
      const query = pageQuery.parse(input);
      signal.throwIfAborted();
      const rows = await listSessions(home, { limit: query.offset + query.limit + 1 });
      signal.throwIfAborted();
      return {
        sessions: rows.slice(query.offset, query.offset + query.limit).map((row) => ({
          id: row.id,
          title: clean(row.title.split(/\r?\n/)[0] ?? ""),
          created: row.created,
          updated: row.updated.toISOString(),
          turns: row.turns,
        })),
        nextOffset: rows.length > query.offset + query.limit ? query.offset + query.limit : null,
      };
    },
    async read(id: string, signal: AbortSignal): Promise<SavedSessionTranscript> {
      if (!SESSION_ID.test(id)) throw new JobError(400, "Invalid saved session identifier");
      signal.throwIfAborted();
      let rows: unknown[];
      try {
        rows = await readLog(fileOf(home, id));
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === "ENOENT")
          throw new JobError(404, "Saved session was not found");
        if (error instanceof DamagedLogError) throw new JobError(409, "The saved session log is damaged");
        throw error;
      }
      signal.throwIfAborted();
      const header = z.object({ kind: z.literal("session"), id: z.string() }).safeParse(rows[0]);
      if (!header.success || header.data.id !== id)
        throw new JobError(409, "The saved session header is invalid");
      const committed = new Set(
        rows.flatMap((row) => {
          const parsed = commitRow.safeParse(row);
          return parsed.success ? [parsed.data.turn] : [];
        }),
      );
      const messages: SavedSessionTranscript["messages"] = [];
      let partial = "",
        turn: string | null = null,
        lastTime = "",
        partialSequence = 0;
      const flush = () => {
        if (partial)
          messages.push({
            turn,
            sequence: partialSequence,
            role: "assistant",
            text: clean(partial),
            at: lastTime,
            sources: [],
            partial: true,
          });
        partial = "";
      };
      for (const row of rows) {
        const entry = eventRow.safeParse(row);
        if (!entry.success) continue;
        const parsed = parseEnvelope(entry.data.envelope);
        if (!parsed.ok || !parsed.value || parsed.value.parent) continue;
        const envelope = parsed.value;
        if (envelope.session !== id) continue;
        const event = envelope.event;
        if (event.type === "turn.started") {
          flush();
          turn = envelope.turn ?? null;
          messages.push({
            turn,
            sequence: envelope.seq,
            role: "user",
            text: clean(event.question),
            at: envelope.ts,
            sources: [],
          });
        }
        if (event.type === "model.text.delta") {
          partial += event.text;
          lastTime = envelope.ts;
          partialSequence = envelope.seq;
        }
        if (event.type === "turn.completed") {
          const sources = (event.sources ?? []).map((source) => ({
            ...source,
            label: clean(source.label),
            source: clean(source.source),
            ...(source.subject ? { subject: clean(source.subject) } : {}),
          }));
          messages.push({
            turn: envelope.turn ?? turn,
            sequence: envelope.seq,
            role: "assistant",
            text: clean(numberCitations(event.answer, sources)),
            at: envelope.ts,
            sources,
            partial: !committed.has(envelope.turn ?? turn ?? ""),
          });
          partial = "";
        }
        if (event.type === "turn.failed" || event.type === "turn.cancelled") {
          flush();
          messages.push({
            turn: envelope.turn ?? turn,
            sequence: envelope.seq,
            role: "status",
            text: event.type === "turn.failed" ? clean(event.error.message) : "Turn cancelled",
            at: envelope.ts,
            sources: [],
          });
        }
      }
      flush();
      return { id, messages, pendingTurn: turn !== null && !committed.has(turn) };
    },
  };
}
export type SavedSessions = ReturnType<typeof savedSessions>;
