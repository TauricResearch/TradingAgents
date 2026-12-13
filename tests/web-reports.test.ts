import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { test } from "node:test";
import type { ResearchJob } from "../src/contracts/jobs.js";
import { researchReport } from "../src/web/reports.js";

test("research reports preserve citations, partial status and literal untrusted content", () => {
  const job: ResearchJob = {
    id: randomUUID(),
    request: {
      question: '<img src=x onerror="alert(1)">\n# injected heading',
      idempotencyKey: "report",
      research: {
        instrument: "RELIANCE.NS",
        market: "india",
        exchange: "XNSE",
        asset: "stock",
        date: "2026-12-11",
        focus: ["market"],
        detail: "brief",
      },
    },
    status: "capped",
    session: null,
    turn: null,
    created: "2026-12-12T12:00:00Z",
    updated: "2026-12-12T12:01:00Z",
    revision: 1,
    answer:
      "# Findings\n\n**Quoted** price [1]. [Unsafe](javascript:alert%281%29) [Safe](https://example.test/?q=%22)\n\n<script>alert(1)</script>\n\n| Metric | Value |\n| --- | --- |\n| Price | 100 |\n\n> A caveat\n\n3. First\n4. Second\n\n---\n\n```text\nunfinished code",
    sources: [{ n: 1, id: "e1", tool: "quote", label: "<source>", source: "Fixture", asOf: "2026-12-11" }],
    error: null,
    saved: true,
    notices: ["Time limit reached"],
    events: [{ sequence: 1, type: "notice", text: "The answer was cut at the time limit" }],
  };
  const html = researchReport(job, "html");
  assert.match(html, /Status capped/);
  assert.match(html, /Research as of 2026-12-11/);
  assert.match(html, /Time limit reached/);
  assert.match(html, /The answer was cut at the time limit/);
  assert.match(html, /<strong>Quoted<\/strong> price \[1\]/);
  assert.match(html, /<table>/);
  assert.match(html, /<ol start="3">/);
  assert.match(html, /<blockquote>/);
  assert.match(html, /<pre><code>unfinished code<\/code><\/pre>/);
  assert.match(html, /href="https:\/\/example.test/);
  assert.doesNotMatch(html, /<script>|<img|href="javascript:/);
  assert.match(html, /&lt;source&gt;/);
  const markdown = researchReport(job, "md");
  assert.match(markdown, /Status capped/);
  assert.match(markdown, /\\# injected heading/);
  assert.match(markdown, /unfinished code\n```\n\n## Sources/);
  assert.match(markdown, /\\\[1\\\] quote/);
  assert.match(markdown, /2026-12-11/);

  assert.match(researchReport({ ...job, sources: [] }, "html"), /No source citations were recorded/);
  assert.throws(() => researchReport({ ...job, status: "running" }, "html"), /must finish/);
  assert.throws(() => researchReport({ ...job, answer: " " }, "md"), /has no report/);
});
