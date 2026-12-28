// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";

import { TauricClient } from "../dist/data/tauric/client.js";
import profile from "./fixtures/tauric-v2-profile.json" with { type: "json" };

function client(body, version = "2.2.3") {
  return new TauricClient({
    apiKey: "unused",
    fetch: async () =>
      Response.json(body, {
        headers: { "x-tauric-api-version": version },
      }),
  });
}

test("a 2.2.3 profile keeps its data and gains only the two required nulls", async () => {
  const answer = await client(profile).profile("AAPL");
  assert.deepEqual(answer, {
    ...profile,
    fund_family: null,
    instrument: { ...profile.instrument, listing: { ...profile.instrument.listing, id: null } },
  });
});

test("a 2.x response that already supplies the new fields keeps their values", async () => {
  const body = structuredClone(profile);
  body.instrument.key = "security:TEST";
  body.instrument.name = "Example Fund";
  body.sector = null;
  body.sector_key = null;
  body.fund_family = "Example Funds";
  body.instrument.listing.id = "lst_1w";
  assert.deepEqual(await client(body).profile("TEST"), body);
});

test("a 2.x profile with no listing keeps the null listing", async () => {
  const body = structuredClone(profile);
  body.instrument.listing = null;
  assert.deepEqual(await client(body).profile("AAPL"), { ...body, fund_family: null });
});

test("analyst consensus gains a listing id but no profile fields", async () => {
  const body = {
    instrument: profile.instrument,
    dataset_status: { ...profile.dataset_status, dataset: "analyst" },
    field_states: {},
    recommendation: null,
    target_mean_price: null,
    target_high_price: null,
    target_low_price: null,
    target_median_price: null,
    number_of_analysts: null,
    ratings_total: null,
    strong_buy: null,
    buy: null,
    hold: null,
    sell: null,
    strong_sell: null,
    trailing_eps: null,
    forward_eps: null,
  };
  const answer = await client(body).securityAnalyst("AAPL");
  assert.equal(answer.instrument.listing.id, null);
  assert.equal("fund_family" in answer, false);
});

test("3.0 responses still have to provide the required fields", async () => {
  await assert.rejects(client(profile, "3.0.0").profile("AAPL"), {
    kind: "unavailable",
    message: /fund_family/,
  });
});
