// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { TauricApplications } from "../dist/data/tauric/applications.js";
import { TauricClient } from "../dist/data/tauric/client.js";

const apiKey = "fixture";
const page = { object: "list", data: [], next_cursor: null };

function unavailable({
  seconds = "0",
  advice = "true",
  retry = "later",
  code = "temporarily_unavailable",
} = {}) {
  const headers = new Headers();
  if (seconds !== null) headers.set("Retry-After", seconds);
  if (advice !== null) headers.set("x-should-retry", advice);
  return Response.json(
    { error: { type: "server_error", code, param: null, message: "Try later", retry } },
    { status: 503, headers },
  );
}

test("a briefly unavailable data read can recover once", async () => {
  let calls = 0;
  const fetch = async () => (++calls === 1 ? unavailable({ seconds: "1" }) : Response.json(page));
  const start = performance.now();
  assert.deepEqual(await new TauricClient({ apiKey, fetch }).series(), page);
  assert.equal(calls, 2);
  assert.ok(performance.now() - start >= 990);
});

test("a second 503 reaches the caller even when it also advises a retry", async () => {
  let calls = 0;
  const fetch = async () => (++calls <= 2 ? unavailable() : Response.json(page));
  await assert.rejects(new TauricClient({ apiKey, fetch }).series(), {
    kind: "unavailable",
    details: {
      source: "Tauric",
      status: 503,
      code: "temporarily_unavailable",
      retry: "later",
      retryAfterMs: 0,
    },
  });
  assert.equal(calls, 2);
});

for (const options of [
  { advice: "false" },
  { advice: null },
  { retry: "never" },
  { retry: "change_request" },
  { code: "other" },
  { seconds: null },
  { seconds: "-1" },
  { seconds: "0.5" },
  { seconds: "bad" },
  { seconds: "31" },
]) {
  test(`a 503 with ${JSON.stringify(options)} is returned immediately`, async () => {
    let calls = 0;
    const fetch = async () => (++calls === 1 ? unavailable(options) : Response.json(page));
    await assert.rejects(
      new TauricClient({ apiKey, fetch }).series(),
      (e) => e.kind === "unavailable" && e.details.status === 503,
    );
    assert.equal(calls, 1);
  });
}

test("the applications client never replays a write on 503", async () => {
  let calls = 0;
  const fetch = async () => (++calls === 1 ? unavailable() : new Response(null, { status: 204 }));
  const apps = new TauricApplications({ apiKey, fetch, application: "fixture" });
  await assert.rejects(
    apps.deleteSession("example"),
    (e) => e.kind === "unavailable" && e.details.status === 503,
  );
  assert.equal(calls, 1);
});
