// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
/**
 * Tauric API 2.x read as 3.0.0, the version everything else here is written for: an answer that says a
 * 2.x version produced it is rewritten in the 3.0.0 form, which the pinned document then checks.
 */
type Json = Record<string, unknown>;

export async function reading2(response: Response): Promise<Response> {
  if (
    !response.ok ||
    !response.headers.get("x-tauric-api-version")?.startsWith("2.") ||
    !response.headers.get("content-type")?.startsWith("application/json")
  )
    return response;
  return new Response(JSON.stringify(as3(await response.json())), response);
}

/** A 2.x answer in the 3.0.0 form: each block whose form changed, in the answers we read. */
function as3(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(as3);
  if (value === null || typeof value !== "object") return value;
  const block = Object.fromEntries(Object.entries(value).map(([key, inner]) => [key, as3(inner)]));
  if ("to_value" in block) return change(block);
  if ("continuity_coverage" in block) return { ...block, registrants: registrants(block) };
  if ("cusip_state" in block) return { ...block, ...holdersComplete(block) };
  // 3.0 requires these nullable fields. Analyst consensus also has a dataset_status.
  if ((block.dataset_status as Json | undefined)?.dataset === "profile")
    return { fund_family: null, ...block };
  if (typeof block.state === "string" && "last_listed_date" in block && "delisting_reason" in block)
    return { id: null, ...block };
  if ("explains" in block) {
    const { held, explains, ...pool } = block;
    return { ...pool, reserved_credits: held, description: explains };
  }
  // A row's own filer is the earlier registrant when successions lie between it and the company.
  if (Array.isArray(block.via))
    return { ...block, via: block.via.length ? { cik: block.cik, name: null } : null };
  return block;
}

/** The five fields 3.0.0 keeps; the unit only where it is not the value's own. */
function change({ absolute, absolute_unit, percent, from_value, from_period }: Json): Json {
  const kind = (absolute_unit as Json | null)?.kind;
  const own = kind !== "percentage_points" && kind !== "index_points";
  return { absolute, absolute_unit: own ? null : absolute_unit, percent, from_value, from_period };
}

/** The two reasons 3.0.0 adds for a filer whose records may be missing; the second only where no other applies. */
function registrants({ registrants, continuity_coverage }: Json): Json[] {
  const { stop } = continuity_coverage as { stop: Json | null };
  return (registrants as Json[]).map((filer) => {
    if (filer.facts_pending) return { ...filer, complete_reason: "newest_report_pending" };
    if (filer.complete === true && stop?.reason === "unconfirmed")
      return { ...filer, complete: false, complete_reason: "earlier_registrant_unconfirmed" };
    return filer;
  });
}

function holdersComplete({ cusip_state, period_complete, historical_cusips }: Json): Json {
  if (cusip_state !== "matched") return { complete: false, complete_reason: cusip_state };
  const complete = period_complete === true && (historical_cusips as Json).complete !== false;
  return { complete, complete_reason: complete ? null : "possibly_incomplete" };
}
