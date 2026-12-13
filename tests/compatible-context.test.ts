// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { openAICompatibleClient } from "../src/models/openai-compatible.js";

for (const numCtx of [undefined, 16384]) {
  test(`compatible context allocation ${numCtx ?? "unset"}`, async () => {
    let body: Record<string, unknown> = {};
    const client = openAICompatibleClient({
      baseURL: "https://example.test/v1",
      model: "local",
      ...(numCtx ? { numCtx } : {}),
      fetch: async (_input, init) => {
        body = JSON.parse(String(init?.body));
        return new Response(
          'data: {"id":"test","object":"chat.completion.chunk","created":0,"model":"local","choices":[{"index":0,"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
          {
            headers: { "content-type": "text/event-stream" },
          },
        );
      },
    });
    for await (const _chunk of client.stream({
      system: "Answer",
      messages: [{ role: "user", text: "Hi" }],
      tools: [],
    })) {
    }
    assert.equal(body.num_ctx, numCtx);
    assert.deepEqual(body.options, numCtx ? { num_ctx: numCtx } : undefined);
  });
}
