/** The user guide must describe the room details panel (t40 AC-32, UX-33). */
import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

// vitest runs from ui/
const guide: string = readFileSync("../HUONG_DAN.md", "utf8");
const start = guide.indexOf("## 3m. Giao diện web");
const web = guide.slice(start, guide.indexOf("\n## ", start + 1)).replace(/\\\|/g, "|");

const ROOMS = ["market", "strategy", "analysts", "trading", "risk", "account", "news", "debate"];
const BUTTONS: [string, string][] = [
  ["#/?section=market", "Mở Dashboard"],
  ["#/control?filter=ranking", "Mở Điều khiển"],
  ["#/control?section=reports", "Mở Điều khiển"],
  ["#/?section=holdings", "Mở Dashboard"],
  ["#/?section=alerts", "Mở Dashboard"],
  ["#/account", "Mở Tài khoản"],
  ["#/control?filter=research", "Mở Điều khiển"],
];

test("section 3m exists", () => expect(start).toBeGreaterThanOrEqual(0));

test("the URL form is documented", () => expect(web).toContain("#/office?room="));

test.each(ROOMS)("room id %s is documented", (id) => expect(web).toContain(`\`${id}\``));

test.each(["Back", "Escape", "✕", "nền"])("closing way %s is documented", (w) =>
  expect(web).toContain(w));

test.each(BUTTONS)("the button row %s → %s is documented", (href, label) =>
  expect(web).toContain(`| \`${href}\` | ${label} |`));

test("the old sentence is gone", () =>
  expect(web).not.toContain("Bấm vào một phòng để sang màn liên quan"));
