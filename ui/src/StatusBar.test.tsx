import { render, screen } from "@testing-library/react";
import { test, expect } from "vitest";
import { StatusBarView } from "./StatusBar";
import type { Status } from "./api";

const STATUS: Status = {
  scan: { running: true, last_ok: "10:32", next_at: "10:34" },
  tcbs: { signed_in: true, expired: false, expires_at: "2026-11-13T10:32", seconds_left: 82800 },
  docgraph: { configured: true, url: "http://localhost:9200" },
  collect: { day: "2026-11-11", at: "2026-11-11T23:15" },
};

test("statusbar shows all four items", () => {
  render(<StatusBarView status={STATUS} />);
  expect(screen.getByText(/TCBS/)).toBeInTheDocument();
  expect(screen.getByText(/Quét/)).toBeInTheDocument();
  expect(screen.getByText(/DocGraph/)).toBeInTheDocument();
  expect(screen.getByText(/Collect/)).toBeInTheDocument();
});

test("statusbar tcbs expired links to control", () => {
  const expired: Status = { ...STATUS, tcbs: { ...STATUS.tcbs, expired: true, signed_in: false } };
  render(<StatusBarView status={expired} />);
  const el = screen.getByText(/hết hạn/);
  expect(el.closest("a")?.getAttribute("href")).toBe("#/control");
});

test("statusbar scan shows not running", () => {
  const noLoop: Status = { ...STATUS, scan: { running: false } };
  render(<StatusBarView status={noLoop} />);
  expect(screen.getByText(/Không chạy/)).toBeInTheDocument();
});
