import { cleanup, render, screen, within } from "@testing-library/react";
import { office } from "./fixtures";
import PriceBoard from "./PriceBoard";

afterEach(cleanup);

const rows = (c: HTMLElement) => [...c.querySelectorAll("tbody tr")];
const cells = (tr: Element) => [...tr.children].map((c) => c.textContent);
const classes = (tr: Element) => [...tr.querySelectorAll("td")].map((c) => c.className);

test("a named table with the columns in order, one formatted row per holding", () => {
  const { container } = render(<PriceBoard board={office.board} />);
  const region = screen.getByRole("region", { name: "Bảng giá danh mục" });
  expect(within(region).getByRole("table", { name: "Bảng giá danh mục" }))
    .toHaveAccessibleDescription("Trực tiếp · 13:14 ngày 06/11");
  expect([...container.querySelectorAll("thead th")].map((t) => t.textContent))
    .toEqual(["Mã", "Giá", "+/-", "%", "KL", "Giá vốn", "Lãi/lỗ"]);
  expect(region).toHaveTextContent("3 mã");
  const [hdb, mwg, tcb] = rows(container);
  expect(cells(hdb)).toEqual(["HDB", "22.500", "+50", "+0,22%", "5", "21.806", "+3,18%"]);
  expect(cells(mwg)).toEqual(["MWG", "60.000", "0", "0,00%", "100", "—", "—"]);
  expect(cells(tcb).slice(1)).toEqual(["21.650", "−300", "−1,37%", "433", "22.909", "−5,50%"]);
  expect(within(hdb as HTMLElement).getByRole("link")).toHaveAttribute("href", "#/chart/HDB");
  expect(hdb.querySelector("th")).toHaveAttribute("scope", "row");
  expect(container.querySelector(".board-scroll")).toHaveAttribute("tabindex", "0");
});

test("price cells are coloured by the change, profit by its own sign", () => {
  const { container } = render(<PriceBoard board={office.board} />);
  const [hdb, mwg, tcb] = rows(container);
  expect(classes(hdb)).toEqual(["px-up", "px-up", "px-up", "", "", "px-up"]);
  expect(classes(mwg)).toEqual(["px-ref", "px-ref", "px-ref", "", "", "px-none"]);
  expect(classes(tcb)).toEqual(["px-down", "px-down", "px-down", "", "", "px-down"]);
});

test("missing prices are dashes in the unknown colour", () => {
  const row = { ...office.board.rows[0], price: null, change: null, change_pct: null, shares: null, unrealized_pct: 0 };
  const { container } = render(<PriceBoard board={{ ...office.board, rows: [row] }} />);
  expect(cells(rows(container)[0])).toEqual(["HDB", "—", "—", "—", "—", "21.806", "0,00%"]);
  expect(classes(rows(container)[0])).toEqual(["px-none", "px-none", "px-none", "", "", "px-ref"]);
});

test("a row with an alert is marked by more than colour", () => {
  const { container } = render(<PriceBoard board={office.board} />);
  const [hdb, , tcb] = rows(container);
  expect(tcb).toHaveClass("board-alert");
  expect(tcb.querySelector(".board-flag")).toHaveTextContent("!");
  expect(tcb.querySelector(".board-flag")).toHaveAttribute("aria-hidden", "true");
  expect(within(tcb as HTMLElement).getByRole("link")).toHaveAccessibleName(/^Có cảnh báo: ?TCB$/);
  expect(hdb).not.toHaveClass("board-alert");
  expect(hdb.querySelector(".board-flag, .sr-only")).toBeNull();
});

test.each([
  ["live", "2026-11-29T10:46", "Trực tiếp · 10:46 ngày 29/11"],
  ["last", "2026-11-28T14:45", "Phiên gần nhất · 14:45 ngày 28/11"],
  ["close", "2026-11-28", "Giá đóng cửa · 28/11"],
  [null, "2026-11-28", "—"],
  ["live", null, "—"],
] as const)("subline for %s at %s", (kind, as_of, text) => {
  const { container } = render(<PriceBoard board={{ ...office.board, kind, as_of }} />);
  expect(container.querySelector(".board-sub")!.textContent).toBe(text);
});

test("no holdings: no data row, no count, and the board says so", () => {
  const { container } = render(<PriceBoard board={{ as_of: null, kind: null, rows: [] }} />);
  expect(rows(container)).toHaveLength(0);
  expect(screen.getByText("Chưa nắm giữ mã nào")).toBeInTheDocument();
  expect(container.querySelector(".board-count")).toBeNull();
});
