// Copyright 2026 Tauric Research
// SPDX-License-Identifier: Apache-2.0
import { expect, test } from "bun:test";
import { type EventEnvelope, type ModelChunk, parseEnvelope } from "../src/contracts/index.js";
import { EVIDENCE } from "../src/contracts/limits.js";
import type { News } from "../src/data/capabilities.js";
import { Engine } from "../src/engine/engine.js";
import { runHeadless } from "../src/headless/run.js";
import { calcTool } from "../src/tools/calc.js";
import { EvidenceStore } from "../src/tools/evidence-store.js";
import { newsTool } from "../src/tools/news.js";
import { resolveReferences } from "../src/tools/references.js";
import { ToolRegistry } from "../src/tools/registry.js";

const articles = Array.from({ length: 8 }, (_, i) => ({
  id: `art_${i + 1}`,
  title: `Story ${i + 1}`,
  publisher: `Outlet ${i + 1}`,
  published_at: `${i < 4 ? 2026 : 2025}-10-${28 - i}T12:30:00Z`,
  time_kind: i === 7 ? "listed" : "published",
  url: `https://example.org/news/${i + 1}`,
  annotations: { summary: "private summary", impact: "high" },
}));

/** Run scripted tool calls and a citation through the JSON writer, with no network or credentials. */
async function search(
  fetch: News["articles"],
  calls: ModelChunk[] = [{ type: "tool-call", callId: "search", name: "news", args: {} }],
  onCompleted?: (call: string) => void,
) {
  const evidence = new EvidenceStore(undefined, { records: [], next: 4 });
  const news = newsTool({
    articles: fetch,
    async article() {
      throw new Error("unexpected article lookup");
    },
  });
  let asked = false;
  const engine = new Engine({
    evidence,
    version: "test",
    now: () => new Date("2026-12-01T00:00:00Z"),
    registry: new ToolRegistry([news, calcTool()]),
    main: { name: "main", system: "", tools: ["news", "calc"], caps: { steps: 2 } },
    client: {
      model: "offline",
      async *stream(): AsyncIterable<ModelChunk> {
        const usage = { inputTokens: 10, outputTokens: 10 };
        if (!asked) {
          asked = true;
          yield* calls;
          yield { type: "finish", reason: "tool-calls", usage };
        } else {
          yield { type: "text", text: "Reported [e4]." };
          yield { type: "finish", reason: "stop", usage };
        }
      },
    },
  });
  const lines: EventEnvelope[] = [];
  const { code } = await runHeadless(engine, "News?", {
    format: "jsonl",
    out: {
      write(text, done) {
        const line: EventEnvelope = JSON.parse(text);
        lines.push(line);
        if (line.event.type === "tool.completed") onCompleted?.(line.event.call);
        done?.();
      },
    },
    err: { write: (_, done) => done?.() },
  });
  expect(code).toBe(0);
  const envelope = lines.find(({ event }) => event.type === "tool.completed");
  if (envelope?.event.type !== "tool.completed") throw new Error("missing news result");
  expect(parseEnvelope(envelope)).toEqual({ ok: true, value: envelope });
  return { evidence, event: envelope.event, lines };
}

const provider = { source: "Fixture", after: [], notes: [], syncs: true as const };

test("all eight news articles resolve by evidence path behind the three-row preview", async () => {
  const { event, evidence, lines } = await search(async () => ({
    ...provider,
    data: { articles, next_cursor: "private cursor" },
  }));
  expect(event.evidence).toBe("e4");
  expect(event.summary).toBe("8 articles (more exist)");
  expect(event.preview?.rows).toEqual([
    ["Oct 28", "Outlet 1", "Story 1"],
    ["Oct 27", "Outlet 2", "Story 2"],
    ["Oct 26", "Outlet 3", "Story 3"],
  ]);
  expect(event.preview?.more).toBe(5);
  expect(JSON.stringify(lines)).not.toContain("private");
  expect(lines.find(({ event }) => event.type === "turn.completed")?.event).toMatchObject({
    answer: "Reported [e4].",
    sources: [{ id: "e4", tool: "news", n: 1 }],
  });
  expect(event.articleSources).toEqual(
    articles.map((article, i) => ({
      path: `articles[${i}]`,
      articleId: article.id,
      url: article.url,
      publishedAt: article.published_at,
      timeKind: article.time_kind,
      publisher: article.publisher,
      title: article.title,
    })),
  );
  const scope = evidence.scope("t2", "t2.main", 0, new AbortController().signal);
  for (const { path, articleId } of event.articleSources ?? []) {
    const row = resolveReferences({ ref: event.evidence, path }, scope, scope);
    expect(row).toMatchObject({ ok: true, value: { id: articleId } });
  }
});

test("missing article fields stay null", async () => {
  const { event } = await search(async () => ({
    ...provider,
    data: { articles: [{ id: "art_unknown", title: null }] },
  }));
  expect(event.articleSources).toEqual([
    {
      path: "articles[0]",
      articleId: "art_unknown",
      url: null,
      publishedAt: null,
      timeKind: null,
      publisher: null,
      title: null,
    },
  ]);
});

test("a local-only result keeps the original completion shape", async () => {
  const { event, evidence } = await search(async () => ({
    source: "Local",
    notes: [],
    after: [],
    data: { articles },
  }));
  expect(evidence.get("e4")?.local_only).toBe(true);
  expect(event).not.toHaveProperty("articleSources");
  expect(event.preview?.more).toBe(5);
});

test("an empty page has no preview or article references", async () => {
  const { event } = await search(async () => ({ ...provider, data: { articles: [] } }));
  expect(event.articleSources).toEqual([]);
  expect(event.preview).toBeUndefined();
});

test("a result too large for one session line stays out of the completion event", async () => {
  const url = `https://example.org/${"新".repeat(Math.ceil(EVIDENCE.lineBytes / 3))}`;
  const { event, evidence } = await search(async () => ({
    ...provider,
    data: { articles: [{ id: "art_large", title: "Large", url }] },
  }));
  expect(evidence.get("e4")?.bytes).toBeGreaterThan(EVIDENCE.lineBytes);
  expect(evidence.get("e4")?.local_only).toBeUndefined();
  expect("articleSources" in event).toBe(false);
}, 15_000);

test("out-of-order searches keep their own evidence paths and leave calc unchanged", async () => {
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  const { evidence, lines } = await search(
    async ({ query }) => {
      if (query === "slow") await ready;
      return {
        ...provider,
        data: { articles: [{ id: `art_${query}`, time_kind: "available", title: query ?? null }] },
      };
    },
    [
      { type: "tool-call", callId: "slow", name: "news", args: { query: "slow" } },
      { type: "tool-call", callId: "fast", name: "news", args: { query: "fast" } },
      { type: "tool-call", callId: "sum", name: "calc", args: { expression: "1+1" } },
    ],
    (call) => {
      if (call === "fast") release();
    },
  );
  const done = lines.map(({ event }) => event).filter((event) => event.type === "tool.completed");
  expect(done.find((event) => event.call === "sum")?.articleSources).toBeUndefined();
  expect(done.map((event) => event.call).sort()).toEqual(["fast", "slow", "sum"]);
  const pages = done.filter((event) => event.call !== "sum");
  expect(pages.map((page) => page.call)).toEqual(["fast", "slow"]);
  const scope = evidence.scope("t2", "t2.main", 0, new AbortController().signal);
  for (const page of pages) {
    const id = `art_${page.call}`;
    expect(page.articleSources).toMatchObject([
      { articleId: id, path: "articles[0]", timeKind: "available" },
    ]);
    const row = resolveReferences({ ref: page.evidence, path: "articles[0]" }, scope, scope);
    expect(row).toMatchObject({ ok: true, value: { id } });
  }
});
