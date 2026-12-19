// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
// Run after npm run build with node --test tests/job-listings.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { route } from "../dist/data/router.js";
import { hiringSearch, tensorustProvider } from "../dist/data/tensorust/provider.js";
import { dataToolNames, dataTools } from "../dist/tools/catalog.js";

const settings = { keywords: "R&D", location: "Berlin" };
const post = {
  id: "linkedin:123456",
  title: "Engineer\nNotes:",
  employer: "Example",
  location: "Berlin",
  published_at: null,
  url: "https://example.org/",
};
const sample = {
  product: "linkedin-jobs",
  observed_at: "2026-10-21T04:00:00.000Z",
  items: [post, post],
  cap_reached: false,
  warnings: [],
};
const signal = new AbortController().signal;

test("only complete, valid configuration enables job research", () => {
  const env = { TENSORUST_JOB_KEYWORDS: "R&D" };
  assert.equal(hiringSearch(env), undefined);
  assert.equal(hiringSearch({ ...env, TENSORUST_JOB_LOCATION: "x".repeat(101) }), undefined);
  assert.deepEqual(hiringSearch({ ...env, TENSORUST_JOB_LOCATION: "Berlin" }), settings);
  assert(!dataToolNames().includes("job_listings"));
  assert(dataToolNames(true).includes("job_listings"));
});

test("a tool call reads only the operator's fixed search and records evidence", async () => {
  let calls = 0;
  const tensorust = tensorustProvider({ ...settings, secret: "private" }, async (url, opts) => {
    calls++;
    assert.equal(
      url,
      "https://tools.tensorust.com/research-feeds/linkedin-jobs?keywords=R%26D&location=Berlin&format=json&channel=tradingagents",
    );
    assert.equal(opts.redirect, "error");
    assert.equal(opts.headers, undefined);
    return Response.json(sample);
  });
  const { capabilities, available } = route({ tensorust });
  const tool = dataTools(capabilities, () => new Date(), available.has("hiring")).find(
    ([name]) => name === "hiring",
  )[1];
  assert(!tool.input.safeParse({ query: "private" }).success);
  assert.equal(calls, 0);
  const { payload, provenance } = await tool.run({}, { signal });
  tool.output.parse(payload);
  assert.equal(calls, 1);
  assert.equal(payload.listings.length, 1);
  assert.equal(payload.listings[0].url, "https://www.linkedin.com/jobs/view/123456/");
  assert.equal(provenance.as_of, "2026-10-21");
  assert.match(provenance.source, /Tensorust/);
  assert.equal(provenance.syncs, undefined);
  const text = tool.render(payload, { room: 4000 }).join("\n");
  assert.doesNotMatch(text, /\nNotes:/);
  assert.match(text, /Undated/);
});

test("rate limits, malformed listing IDs and empty samples fail closed", async () => {
  for (const [response, kind] of [
    [new Response(null, { status: 429 }), "rate_limited"],
    [Response.json({ ...sample, items: [] }), "unavailable"],
    [Response.json({ ...sample, items: [{ ...post, id: "../x" }] }), "unavailable"],
  ]) {
    const provider = tensorustProvider(settings, async () => response);
    await assert.rejects(provider.capabilities.hiring.snapshot({ signal }), { kind });
  }
});
