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

/** The bodies of every ``@media <query>`` block, found by matching braces. */
const media = (query: string) => {
  const found: string[] = [];
  const head = `@media ${query} {`;
  for (let at = css.indexOf(head); at >= 0; at = css.indexOf(head, at + 1)) {
    let depth = 1, i = at + head.length;
    for (; depth > 0 && i < css.length; i++) depth += css[i] === "{" ? 1 : css[i] === "}" ? -1 : 0;
    found.push(css.slice(at + head.length, i - 1));
  }
  return found;
};
/** The stylesheet without any @media block: what holds at every width. */
const base = ["(prefers-color-scheme: dark)", "(max-width: 899.98px)", "(max-width: 599.98px)",
  "(prefers-reduced-motion: reduce)", "(max-width: 900px)", "(max-width: 600px)", "(max-width: 1199.98px)",
  "(min-width: 1200px)"].flatMap(media).reduce((all, block) => all.replace(block, ""), css);
/** The declarations of the rules in ``sheet`` that list exactly ``selector``. */
const body = (sheet: string, selector: string) =>
  [...sheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => selectors(m[1].trim()).includes(selector)).map((m) => m[2]).join(";");
const wide = () => media("(min-width: 1200px)").join("\n");
const areas = (text: string) => /grid-template-areas:\s*([^;}]+)/.exec(text)?.[1].trim();

test("flat grid: three columns, the tower in the middle, the board across the second row (AC-25, AC-44)", () => {
  const office = body(base, ".office");
  expect(office).toMatch(/grid-template-columns:\s*repeat\(3, minmax\(0, 1fr\)\)/);
  expect(areas(office)).toBe('"att tower agents" "board board board" "r1 r2 r3" "r4 r5 r6" "r7 r8 ." "tick tick tick"');
  for (let n = 1; n <= 8; n++) expect(body(base, `.rooms .room:nth-child(${n})`)).toContain(`grid-area: r${n}`);
  expect(body(base, ".office-floor")).toMatch(/display:\s*contents/);
  expect(body(base, ".rooms")).toMatch(/display:\s*contents/);
});

test("below 1200px: two columns, then one, whatever the chosen view, and no toggle (AC-25, AC-35, AC-44)", () => {
  const mid = media("(max-width: 1199.98px)").join("\n");
  expect(body(mid, ".view-toggle")).toMatch(/display:\s*none/);
  expect(body(mid, ".office")).toMatch(/grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\)/);
  expect(areas(body(mid, ".office")))
    .toBe('"att att" "tower agents" "board board" "r1 r2" "r3 r4" "r5 r6" "r7 r8" "tick tick"');
  const narrow = media("(max-width: 899.98px)").map((b) => body(b, ".office")).join("");
  expect(narrow).toMatch(/grid-template-columns:\s*minmax\(0, 1fr\)/);
  expect(areas(narrow)).toBe('"att" "tower" "board" "agents" "r1" "r2" "r3" "r4" "r5" "r6" "r7" "r8" "tick"');
  // the narrower rule comes after the wider one, so it wins
  expect(css.lastIndexOf("@media (max-width: 899.98px)")).toBeGreaterThan(css.indexOf("@media (max-width: 1199.98px)"));
  // .office-3d says nothing outside the 1200px block
  expect(css.replace(wide(), "")).not.toContain(".office-3d");
});

test("3D: each room takes its own cell and the floor is a tiled, walled plan (AC-38, AC-39)", () => {
  const plan = wide();
  expect(areas(body(plan, ".office-3d"))).toBe('"att tower agents" "floor floor floor" "tick tick tick"');
  for (const id of ["market", "news", "analysts", "strategy", "debate", "trading", "risk", "account"]) {
    expect(body(plan, `.office-3d .rooms [data-room="${id}"]`).trim()).toBe(`grid-area: ${id};`);
  }
  expect(body(plan, ".office-3d .board")).toMatch(/grid-area:\s*board/);
  const floor = body(plan, ".office-3d .office-floor");
  expect(floor).toMatch(/background-image:\s*linear-gradient\(var\(--floor-line\)/);
  expect(floor).toMatch(/background-size:\s*32px 32px/);
  expect(floor).toMatch(/border:\s*8px solid var\(--wall\)/);
  // rules that reach a room through data-room alone must not tilt it either
  expect(plan).not.toMatch(/rotate|skew|perspective|translateZ/i);
});

test("3D: every room's door is on the side facing the board; decorations take no click (AC-34, AC-40)", () => {
  const plan = wide();
  const doors = {
    market: "bottom", news: "bottom", analysts: "bottom", strategy: "right", debate: "left",
    trading: "top", risk: "top", account: "top",
  };
  for (const [id, side] of Object.entries(doors)) {
    const door = body(plan, `.office-3d [data-room="${id}"]::after`);
    expect(door).toMatch(new RegExp(`(^|;)\\s*${side}:\\s*-6px`));
    // as thick as the wall, so it never reaches the text inside
    expect(door).toMatch(side === "left" || side === "right" ? /width:\s*6px/ : /height:\s*6px/);
  }
  for (const s of [".office-3d .room::after", ".office-3d .office-floor::after", ".office-3d .desks"]) {
    expect(body(plan, s)).toMatch(/pointer-events:\s*none/);
  }
  expect(body(plan, ".office-3d .desks")).toMatch(/flex-wrap:\s*wrap/);
  expect(body(plan, ".office-3d .desks")).not.toMatch(/position:\s*absolute/);
  expect(body(plan, ".office-3d .room")).toMatch(/min-height:\s*150px/);
});

test("board colours, tabular digits, inner scroll under a fixed header (AC-42, AC-43, AC-44)", () => {
  for (const [name, colour] of [["up", "up"], ["down", "down"], ["ref", "warn"], ["none", "muted"]]) {
    expect(body(base, `.board-table .px-${name}`)).toContain(`color: var(--${colour})`);
  }
  expect(body(base, ".board-table")).toMatch(/font-variant-numeric:\s*tabular-nums/);
  expect(body(base, ".board")).toMatch(/background:\s*var\(--board-bg\)/);
  expect(body(base, ".board")).toMatch(/min-width:\s*0/);
  expect(body(base, ".board-scroll")).toMatch(/max-height:\s*234px/);
  expect(body(base, ".board-scroll")).toMatch(/overflow:\s*auto/);
  expect(body(base, ".board-table thead th")).toMatch(/position:\s*sticky;\s*top:\s*0/);
});

test("the board is darker than the floor in every theme (AC-42)", () => {
  const light = (hex: string) =>
    [1, 3, 5].reduce((sum, i, n) => sum + parseInt(hex.slice(i, i + 2), 16) * [0.2126, 0.7152, 0.0722][n], 0);
  const themes = [...css.matchAll(/--floor:\s*(#\w{6});[^}]*?--board-bg:\s*(#\w{6});/g)];
  expect(themes).toHaveLength(4);
  for (const [, floor, board] of themes) expect(light(board)).toBeLessThan(light(floor));
});

test("deep link target: pulse once, stand still under reduced motion (t39 AC-31)", () => {
  const target = body(base, ".deep-target");
  expect(target).toMatch(/outline:\s*2px solid var\(--accent\)/);
  expect(target).toMatch(/animation:\s*deep-pulse 2s ease-out/);
  expect(css).toContain("@keyframes deep-pulse");
  const row = ".dashboard-table tr.deep-target > td";
  expect(body(base, ".dashboard-table tr.deep-target")).toMatch(/outline-offset:\s*-2px/);
  expect(body(base, row)).toMatch(/animation:\s*deep-row 2s/);
  for (const s of ["[data-section]", "tr[data-symbol]"]) {
    expect(body(base, s)).toMatch(/scroll-margin-top:\s*64px/);
    expect(body(base, `${s}:focus:not(.deep-target)`)).toMatch(/outline:\s*none/);
  }
  const still = media("(prefers-reduced-motion: reduce)").join("\n");
  for (const s of [".deep-target", row]) {
    expect(body(still, s)).toMatch(/animation:\s*none/);
    expect(body(still, s)).toMatch(/transition:\s*none/);
  }
  expect(body(still, row)).toMatch(/background:\s*var\(--accent-bg\)/);
  // the static outline stays
  expect(body(still, ".deep-target")).not.toMatch(/outline/);
});

test("reduced motion stops floor, flash and ticker; hover and focus pause it (AC-24, AC-34, AC-43)", () => {
  const still = media("(prefers-reduced-motion: reduce)").join("\n");
  for (const s of [".office-floor", ".office-floor *"]) {
    expect(body(still, s)).toMatch(/transition:\s*none !important/);
    expect(body(still, s)).toMatch(/animation:\s*none !important/);
  }
  for (const s of [".flash-up", ".flash-down", ".ticker.running .ticker-track"]) {
    expect(body(still, s)).toMatch(/animation:\s*none/);
  }
  // after the rules it overrides
  expect(css.lastIndexOf("@media (prefers-reduced-motion: reduce)")).toBeGreaterThan(css.indexOf("@keyframes ticker"));
  expect(body(base, ".ticker.running .ticker-track")).toMatch(/animation:\s*ticker \d+s linear infinite/);
  for (const s of [".ticker.running .ticker-view:hover .ticker-track",
    ".ticker.running .ticker-view:focus-within .ticker-track", ".ticker.running.paused .ticker-track"]) {
    expect(body(base, s)).toMatch(/animation-play-state:\s*paused/);
  }
});
