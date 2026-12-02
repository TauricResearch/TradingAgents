/** jsdom does no layout: these check what the stylesheet must say about the room cards and the panel. */
import { readFileSync } from "node:fs";

const css: string = readFileSync("src/styles.css", "utf8").replace(/\/\*[\s\S]*?\*\//g, "");
const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({ selector: m[1].trim(), body: m[2] }));
const of = (sel: string) =>
  rules.filter((r) => r.selector.split(",").map((s) => s.trim()).includes(sel)).map((r) => r.body).join(";");

test("room cards show a focus ring and an accent 'Xem chi tiết' on hover and focus (AC-3)", () => {
  expect(of(".room:focus-visible")).toMatch(/outline:\s*2px solid var\(--accent\)/);
  expect(of(".room:focus-visible .room-more")).toMatch(/color:\s*var\(--accent\)/);
  expect(of(".room:focus-visible .room-more")).toMatch(/underline/);
  expect(of(".room-open")).toMatch(/border-color:\s*var\(--accent\)/);
});

test("the panel body scrolls alone and wraps long text (AC-12)", () => {
  const body = of(".room-panel-body");
  expect(body).toMatch(/flex:\s*1/);
  expect(body).toMatch(/min-height:\s*0/);
  expect(body).toMatch(/overflow-y:\s*auto/);
  expect(body).toMatch(/overflow-wrap:\s*anywhere/);
});

test("the layer sits over the page; narrow screens get the whole screen (AC-27)", () => {
  expect(of(".room-panel-layer")).toMatch(/position:\s*fixed/);
  expect(of(".room-panel-layer")).toMatch(/z-index:\s*40/);
  expect(of(".room-panel")).toMatch(/width:\s*min\(440px, 100%\)/);
  expect(css).toMatch(/@media \(max-width: 899\.98px\)\s*\{\s*\.room-panel \{ inset: 0; width: 100%/);
});

test("the opening animation stops under reduced motion (AC-29)", () => {
  const at = css.lastIndexOf("@media (prefers-reduced-motion: reduce)");
  expect(css.slice(at)).toMatch(/\.room-panel,\s*\.room-panel-scrim\s*\{\s*animation:\s*none/);
});
