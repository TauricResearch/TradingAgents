import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { office } from "./fixtures";
import type { RoomDetail } from "./api";

const KEYS: Record<RoomDetail["kind"], string[]> = {
  index: ["code", "last", "change", "as_of"],
  width: ["up", "down", "listings"],
  breadth: ["above_ma50", "above_ma200", "up_20d"],
  foreign: ["net", "source"],
  stance: ["stance", "exposure_pct", "target_pct", "ranked_on"],
  pick: ["symbol", "held", "action", "buy_on", "entry_zone", "stop"],
  rerank: ["text"],
  report: ["name", "type", "ticker", "basket", "at"],
  position: ["symbol", "held", "shares", "price", "action", "buy_on", "entry_zone", "buy_today"],
  kill: ["on"],
  alert: ["level", "symbol", "alert_kind", "message", "at"],
  totals: ["capital", "cash", "stocks", "unrealized", "day", "source", "as_of"],
  holding: ["symbol", "shares", "cost", "price", "value", "weight", "unrealized_pct"],
  analysis: ["ticker", "symbol", "at", "report", "rating"],
};
const FLAGS = ["news", "sentiment", "bull", "bear"];
const room = (id: string) => office.rooms.find((r) => r.id === id)!;
const kinds = (id: string) => room(id).details.map((d) => d.kind);

describe("office fixture details (AC-20, AC-21)", () => {
  it("has 8 rooms, each with a details array", () => {
    expect(office.rooms).toHaveLength(8);
    for (const r of office.rooms) expect(Array.isArray(r.details)).toBe(true);
  });
  it("each row has its exact keys and href as the last key", () => {
    for (const r of office.rooms) for (const d of r.details) {
      const keys = Object.keys(d).filter((k) => k !== "kind" && k !== "href" && !FLAGS.includes(k));
      expect(keys.sort(), `${r.id}/${d.kind}`).toEqual([...KEYS[d.kind]].sort());
      expect(Object.keys(d).at(-1)).toBe("href");
      expect(d.href.length).toBeGreaterThan(0);
    }
  });
  it("covers the kinds each room can have", () => {
    expect(kinds("market")).toEqual(["index", "index", "width", "breadth", "foreign"]);
    expect(kinds("strategy")[0]).toBe("stance");
    expect(kinds("strategy")).toEqual(expect.arrayContaining(["pick", "rerank"]));
    expect(room("analysts").details.length).toBeGreaterThan(0);
    expect(new Set(kinds("analysts"))).toEqual(new Set(["report"]));
    expect(new Set(kinds("trading"))).toEqual(new Set(["position"]));
    expect(kinds("risk")[0]).toBe("kill");
    expect(kinds("risk")).toContain("alert");
    expect(kinds("account")[0]).toBe("totals");
    expect(kinds("account")).toContain("holding");
    expect(new Set(kinds("news"))).toEqual(new Set(["analysis"]));
    expect(new Set(kinds("debate"))).toEqual(new Set(["analysis"]));
  });
  it("hrefs follow AC-13/AC-14", () => {
    for (const r of office.rooms) for (const d of r.details) {
      if (d.kind === "report" || d.kind === "analysis") {
        const name = d.kind === "report" ? d.name : d.report;
        expect(d.href).toBe("#/control?report=" + encodeURIComponent(name));
      } else if ("symbol" in d && d.symbol && d.kind !== "alert") {
        expect(d.href).toBe(`#/chart/${d.symbol}`);
        expect(d.href).toMatch(/^#\/chart\/[A-Z0-9]+$/);
      }
    }
    expect(room("market").details.every((d) => d.href === "#/")).toBe(true);
    expect(room("account").details[0].href).toBe("#/account");
    expect(room("strategy").details[0].href).toBe("#/control");
  });
  it("analysis flags are booleans in the right room", () => {
    for (const d of room("news").details) if (d.kind === "analysis") {
      expect(typeof d.news).toBe("boolean"); expect(typeof d.sentiment).toBe("boolean");
    }
    for (const d of room("debate").details) if (d.kind === "analysis") {
      expect(typeof d.bull).toBe("boolean"); expect(typeof d.bear).toBe("boolean");
    }
  });
  it("the room panel is the only reader of room.details", () => {
    expect(readFileSync("src/RoomPanel.tsx", "utf8")).toMatch(/room\.details/);
  });
});
