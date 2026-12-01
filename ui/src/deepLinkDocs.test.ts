/** The user guide must list every deep link (t39 AC-37, UX-29); a few boundaries of the shared reader. */
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { CONTROL_SECTIONS, DASHBOARD_SECTIONS, hashParams } from "./hashParams";

// vitest runs from ui/
const guide: string = readFileSync("../HUONG_DAN.md", "utf8");
const start = guide.indexOf("## 3m. Giao diện web");
// table cells escape "|"
const web = guide.slice(start, guide.indexOf("\n## ", start + 1)).replace(/\\\|/g, "|");

test.each([
  "#/control?report=…",
  "#/control?filter=all|morning|evening|ranking|research",
  "#/control?section=run|login|reports",
  "#/?section=holdings|alerts|market",
  "#/?symbol=…",
  "Tham số sai hoặc không tồn tại sẽ bị bỏ qua, màn mở như bình thường.",
])("the web UI section of HUONG_DAN.md says %j", (text) => {
  expect(start).toBeGreaterThanOrEqual(0);
  expect(web).toContain(text);
});

test("the documented sections are the ones the code knows", () => {
  expect(CONTROL_SECTIONS).toEqual(["run", "login", "reports"]);
  expect(DASHBOARD_SECTIONS).toEqual(["holdings", "alerts", "market"]);
});

test("only the first ? starts the params", () => {
  expect(hashParams("#/control?report=a?b").get("report")).toBe("a?b");
});

test("a broken value leaves the other params readable (AC-5)", () => {
  expect(hashParams("#/?symbol=%E0%A4%A&section=alerts").get("section")).toBe("alerts");
});

test("the highlight animations run once", () => {
  const css: string = readFileSync("src/styles.css", "utf8");
  const uses = css.match(/animation:[^;}]*deep-(pulse|row)[^;}]*/g) ?? [];
  expect(uses).toHaveLength(2);
  for (const use of uses) expect(use).not.toMatch(/infinite/);
});
