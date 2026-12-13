import { fenceAfter } from "../cli/lex.js";
import { type Part, type Run, reportParts } from "../cli/report/layout.js";
import { printable, sourceLine } from "../contracts/index.js";
import { activeJob, type ResearchJob } from "../contracts/jobs.js";
import { JobError } from "./jobs.js";

function escapeHtml(value: string): string {
  return printable(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function runsHtml(runs: readonly Run[]): string {
  return runs
    .map((run) => {
      let text = escapeHtml(run.text).replaceAll("\n", "<br>");
      if (run.code) text = `<code>${text}</code>`;
      if (run.bold) text = `<strong>${text}</strong>`;
      if (run.italic) text = `<em>${text}</em>`;
      if (run.link) text = `<a href="${escapeHtml(run.link)}" rel="noreferrer">${text}</a>`;
      return text;
    })
    .join("");
}

function partsHtml(parts: readonly Part[]): string {
  return parts
    .map((part): string => {
      switch (part.kind) {
        case "heading": {
          const depth = Math.min(6, Math.max(2, part.depth));
          return `<h${depth}>${runsHtml(part.runs)}</h${depth}>`;
        }
        case "paragraph":
          return `<p>${runsHtml(part.runs)}</p>`;
        case "code":
          return `<pre><code>${escapeHtml(part.text)}</code></pre>`;
        case "quote":
          return `<blockquote>${partsHtml(part.parts)}</blockquote>`;
        case "rule":
          return "<hr>";
        case "list": {
          const tag = part.ordered ? "ol" : "ul";
          const start = part.ordered ? ` start="${part.start}"` : "";
          const items = part.items.map((item) => `<li>${partsHtml(item)}</li>`).join("");
          return `<${tag}${start}>${items}</${tag}>`;
        }
        case "table": {
          const header = part.header.map((cell) => `<th>${escapeHtml(cell)}</th>`).join("");
          const rows = part.rows
            .map((row) => {
              const cells = row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("");
              return `<tr>${cells}</tr>`;
            })
            .join("");
          return `<div class="table"><table><thead><tr>${header}</tr></thead><tbody>${rows}</tbody></table></div>`;
        }
      }
      throw new Error("Unsupported report part");
    })
    .join("\n");
}

function markdownText(value: string): string {
  return printable(value).replace(/[\\`*_[\]()#+!>|~<]/g, (character) => `\\${character}`);
}

export function researchReport(job: ResearchJob, format: "html" | "md"): string {
  if (activeJob(job)) throw new JobError(409, "The research run must finish before exporting a report");
  if (!job.answer.trim()) throw new JobError(404, "This research run has no report");
  const metadata = [
    `Run ${job.id}`,
    `Status ${job.status}`,
    `Updated ${job.updated}`,
    ...(job.request.research
      ? [
          `${job.request.research.asset.replaceAll("_", " ")} ${job.request.research.instrument}`,
          ...(job.request.research.date ? [`Research as of ${job.request.research.date}`] : []),
        ]
      : []),
  ];
  const notices = [
    ...new Set([
      ...job.notices,
      ...job.events.filter((event) => event.type === "notice").map((event) => event.text),
      ...(job.error ? [job.error] : []),
      ...(!job.saved ? ["Job metadata could not be saved."] : []),
      ...(!job.sources.length ? ["No source citations were recorded for this answer."] : []),
    ]),
  ];
  const sources = job.sources.map(sourceLine);
  if (format === "md") {
    const answer = printable(job.answer).trim();
    let fence: string | undefined;
    for (const line of answer.split("\n")) fence = fenceAfter(fence, line);
    return [
      "# Research report",
      metadata.map(markdownText).join("  \n"),
      "## Question",
      markdownText(job.request.question),
      ...notices.map((notice) => `> ${markdownText(notice).replaceAll("\n", "\n> ")}`),
      "## Answer",
      `${answer}${fence ? `\n${fence}` : ""}`,
      ...(sources.length
        ? [
            "## Sources",
            sources.map((source) => `- ${markdownText(source).replaceAll("\n", " ")}`).join("\n"),
          ]
        : []),
      "",
    ].join("\n\n");
  }
  const warnings = notices.map((notice) => `<p class="notice">${escapeHtml(notice)}</p>`).join("\n");
  const sourceList = sources.map((source) => `<li>${escapeHtml(source)}</li>`).join("\n");
  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="referrer" content="no-referrer">
  <title>Research report</title>
  <style>
    body {
      max-width: 900px;
      margin: 40px auto;
      padding: 0 24px;
      font: 16px/1.65 system-ui, sans-serif;
      color: #183329;
      background: #fff;
      overflow-wrap: anywhere;
    }
    h1, h2, h3 { line-height: 1.25; }
    header { border-bottom: 1px solid #ccd8d1; padding-bottom: 20px; }
    .metadata { color: #52665b; font-size: 14px; }
    .notice, blockquote {
      border-left: 3px solid #8ba695;
      padding: 8px 16px;
      background: #f4f7f5;
    }
    pre, .table { overflow: auto; }
    pre { padding: 16px; background: #f4f7f5; }
    table { border-collapse: collapse; width: 100%; }
    td, th { border: 1px solid #ccd8d1; padding: 8px; text-align: left; }
    a { color: #176a4d; }
    @media print { body { margin: 0; max-width: none; } }
  </style>
</head>
<body>
  <main>
    <header>
      <h1>Research report</h1>
      <div class="metadata">${metadata.map(escapeHtml).join("<br>")}</div>
      <h2>Question</h2>
      <p>${escapeHtml(job.request.question).replaceAll("\n", "<br>")}</p>
    </header>
    ${warnings}
    <section aria-label="Answer">${partsHtml(reportParts(job.answer))}</section>
    ${sources.length ? `<section><h2>Sources</h2><ul>${sourceList}</ul></section>` : ""}
  </main>
</body>
</html>`;
}
