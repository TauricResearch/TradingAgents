import { render, screen } from "@testing-library/react";
import { OverviewView } from "./Overview";
import { overview } from "./fixtures";

vi.mock("./Sparkline", () => ({
  default: (p: { stop: number | null; zone: number[] | null }) =>
    <div data-testid="spark" data-stop={String(p.stop)} data-zone={JSON.stringify(p.zone)} />,
}));

test("the overview shows the indices, the account, the tiles and the alerts", () => {
  render(<OverviewView data={overview} />);
  expect(screen.getByText("1.725,36")).toBeInTheDocument();
  expect(screen.getByText("11.065.919")).toBeInTheDocument();
  expect(screen.getByText("−532.809")).toBeInTheDocument();
  expect(screen.getAllByTestId("spark")).toHaveLength(2);
  expect(screen.getByText(/cần bán/)).toBeInTheDocument();
  expect(screen.getByText(/Lần quét tới: 13:16/)).toBeInTheDocument();
  expect(screen.getByText(/so với 2026-11-05/)).toBeInTheDocument();
  expect(screen.queryByText(/Số liệu cũ/)).not.toBeInTheDocument();
});

test("stale data, a red scan and a missing sign-in are said plainly", () => {
  const data = { ...overview, scan: { ...overview.scan, stale: true, red: true, failures: 3, error: "TCBS 500",
    book_error: "TCBS is not signed in" }, tcbs: { ...overview.tcbs, seconds_left: 1200 } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/Số liệu cũ/)).toBeInTheDocument();
  expect(screen.getByText(/Quét lỗi 3 lần liên tiếp: TCBS 500/)).toBeInTheDocument();
  expect(screen.getByText(/tradingagents login tcbs/)).toBeInTheDocument();
  expect(screen.getByText(/Đăng nhập TCBS còn 20 phút/)).toBeInTheDocument();
});

test("an expired TCBS sign-in is said with the command to run", () => {
  const data = { ...overview, tcbs: { signed_in: false, expires_at: "2026-11-05T09:00", seconds_left: null, expired: true } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/Phiên đăng nhập TCBS đã hết hạn/)).toBeInTheDocument();
  expect(screen.getByText("tradingagents login tcbs")).toBeInTheDocument();
});

test("a close shows what it is compared with", () => {
  const data = { ...overview, account: { ...overview.account, ref_as_of: null },
    indices: { VNINDEX: { ...overview.indices.VNINDEX, kind: "close" as const, prev_as_of: "2026-11-05" } } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/giá đóng cửa/)).toBeInTheDocument();
  expect(screen.getByText(/so với 2026-11-05/)).toBeInTheDocument();
});

test("no plan and no account say what to run", () => {
  const data = { ...overview, plan: null, breadth: null, width: null, tiles: [], alerts: [],
    account: { source: null, as_of: null, message: "Chưa có dữ liệu tài khoản: chạy `tradingagents evening VN30 --portfolio tcbs`" } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/tradingagents rank VN30/)).toBeInTheDocument();
  expect(screen.getByText(/Chưa có dữ liệu tài khoản/)).toBeInTheDocument();
});

test("a plan with null fields prints dashes", () => {
  const data = { ...overview, account: { ...overview.account, capital: null },
    plan: { ranked_on: null, stance: null, exposure_pct: null, target_pct: null, triggers: {} } };
  render(<OverviewView data={data} />);
  expect(screen.getByText(/Xếp hạng — · — · — vốn vào cổ phiếu/)).toBeInTheDocument();
});

test("levels reach the sparklines, and an alert tile says so in words", () => {
  render(<OverviewView data={overview} />);
  const sparks = screen.getAllByTestId("spark");
  expect(sparks[0]).toHaveAttribute("data-stop", "20350");
  expect(sparks[1]).toHaveAttribute("data-zone", "[21600,22000]");
  expect(screen.getByText(/TCB · cảnh báo/)).toBeInTheDocument();
  expect(screen.getByRole("complementary", { name: "Cảnh báo" })).toBeInTheDocument();
});

test("a tile with no points, a holiday, a re-rank hint and a yield row", () => {
  const data = { ...overview, tiles: [{ ...overview.tiles[0], points: [] }],
    scan: { ...overview.scan, no_session: true }, rerank: ["TCB lệch kế hoạch"],
    world: [{ symbol: "^TNX", name: "US 10Y", kind: "yield" as const, close: 4.2, change: 5, change_20: -12, date: "2026-11-05" }] };
  render(<OverviewView data={data} />);
  expect(screen.getByText("Chưa có giá trong ngày")).toBeInTheDocument();
  expect(screen.getByText(/không có phiên/)).toBeInTheDocument();
  expect(screen.getByText(/Nên xếp hạng lại: TCB lệch kế hoạch/)).toBeInTheDocument();
  expect(screen.getByText("+5 bp")).toBeInTheDocument();
});

test("the red banners are alerts and the others are statuses", () => {
  const data = { ...overview, scan: { ...overview.scan, red: true, failures: 2, error: "x", stale: true } };
  render(<OverviewView data={data} />);
  expect(screen.getByRole("alert")).toHaveTextContent(/Quét lỗi 2 lần/);
  expect(screen.getByRole("status")).toHaveTextContent(/Số liệu cũ/);
});

test("alerts sidebar shows 'Xem tất cả' link when there are alerts", () => {
  render(<OverviewView data={overview} />);
  const link = screen.getByText(/Xem tất cả/);
  expect(link).toHaveAttribute("href", "#/alerts");
});

test("alerts sidebar hides 'Xem tất cả' link when no alerts", () => {
  render(<OverviewView data={{ ...overview, alerts: [] }} />);
  expect(screen.queryByText(/Xem tất cả/)).not.toBeInTheDocument();
});
