/** jsdom does no layout: these check what the stylesheet must (and must never) say about the office. */
import { readFileSync } from "node:fs";

// vitest runs from ui/
const css: string = readFileSync("src/styles.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");

/** Every innermost rule, those inside @media included. */
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ selector: m[1].trim(), body: m[2] }));
const selectors = (s: string) => s.split(",").map((x) => x.trim());
/** The declarations of every rule that targets exactly an element matching ``subject`` (its last compound). */
const targeting = (subject: RegExp) =>
  rules.filter((r) => selectors(r.selector).some((s) => subject.test(s))).map((r) => r.body).join(";");

test("nothing on the floor plan, the rooms or the board is tilted (AC-38)", () => {
  const touched = rules.filter((r) => /\.(office-floor|room|board)/.test(r.selector));
  expect(touched.length).toBeGreaterThan(20);
  for (const r of touched) {
    expect(`${r.selector} { ${r.body} }`).not.toMatch(/rotate[XYZ3(]|rotate:|skew|perspective|translateZ/i);
  }
});

test("a room grows with its text: no fixed height, no hidden overflow (AC-49)", () => {
  const room = targeting(/\.room(:[\w-]+)?$/);
  expect(room).toMatch(/min-width:\s*0/);
  expect(room).toMatch(/min-height:/);
  expect(room).toMatch(/flex-direction:\s*column/);
  expect(room).not.toMatch(/(^|[;\s])(max-)?height:/);
  expect(room).not.toMatch(/overflow(-[xy])?:\s*hidden/);
});

test("signs stay inside their frames, and long text wraps (AC-49, AC-50)", () => {
  const tag = targeting(/\.room-tag$/);
  expect(tag).toMatch(/max-width:\s*100%/);
  expect(tag).toMatch(/overflow-wrap:\s*anywhere/);
  expect(tag).not.toMatch(/position:\s*absolute/);
  for (const subject of [/\.metrics dd$/, /\.metrics dt$/, /\.room-note$/]) {
    expect(targeting(subject)).toMatch(/overflow-wrap|word-break|text-overflow/);
  }
  expect(targeting(/\.metrics$/)).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\) fit-content\(60%\)/);
  expect(targeting(/\.sec-head$/)).toMatch(/flex-wrap:\s*wrap/);
  expect(targeting(/\.arrow$/)).not.toMatch(/position:\s*absolute/);
});

test("the floor plan exists only from 1200px, with a wider middle column", () => {
  const start = css.indexOf("@media (min-width: 1200px)");
  const plan = css.slice(start, css.indexOf("@media", start + 1));
  expect(plan).toContain('"market news analysts" "strategy board debate" "trading risk account"');
  expect(plan).toContain("minmax(0, 1fr) minmax(0, 1.5fr) minmax(0, 1fr)");
  for (const part of [".office-floor", "[data-room=", ".desk-screen", "border: 6px solid var(--wall)"]) {
    expect(plan).toContain(part);
  }
  // outside it, desks are hidden and nothing else draws the walls
  expect(css.slice(0, start)).toMatch(/\.desks\s*\{\s*display:\s*none/);
  expect(css.slice(0, start)).not.toContain("var(--wall);");
});
