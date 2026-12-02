import type { Account, Overview, Status, ChartData, OfficeData } from "./api";

export const office: OfficeData = {
  now: "2026-11-06T13:14:00+07:00", day: "2026-11-06",
  tower: { agents_running: 1, agents_total: 7, attention: 1, alerts: 2, reports_today: 3, run: null },
  rooms: [
    { id: "market", name: "Phòng Thị trường", href: "#/", note: null, metrics: [
      { label: "VNINDEX", value: -0.00883 }, { label: "VN30", value: -0.0101 }, { label: "Tăng/giảm", value: "0.33/0.63" }], details: [
      { kind: "index", code: "VNINDEX", last: 1725.36, change: -0.00883, as_of: "2026-11-06 13:14", href: "#/" },
      { kind: "index", code: "VN30", last: 1846.39, change: -0.0101, as_of: "2026-11-06 13:14", href: "#/" },
      { kind: "width", up: 330, down: 630, listings: 1000, href: "#/" },
      { kind: "breadth", above_ma50: 0.333, above_ma200: 0.233, up_20d: 0.533, href: "#/" },
      { kind: "foreign", net: -0.026, source: "live", href: "#/" }] },
    { id: "strategy", name: "Phòng Chiến lược", href: "#/control", note: null, metrics: [
      { label: "Quan điểm", value: "defensive" }, { label: "Tỷ trọng CP", value: 30 }, { label: "Mục tiêu", value: 90 },
      { label: "Xếp hạng ngày", value: "2026-11-03" }, { label: "Tín hiệu xếp lại", value: 0 }], details: [
      { kind: "stance", stance: "defensive", exposure_pct: 30, target_pct: 90, ranked_on: "2026-11-03", href: "#/control" },
      { kind: "pick", symbol: "HDB", held: true, action: "buy", buy_on: 2, entry_zone: [21600, 22000], stop: null, href: "#/chart/HDB" },
      { kind: "rerank", text: "TCB: xếp lại xuống", href: "#/control" }] },
    { id: "analysts", name: "Phòng Phân tích", href: "#/control", note: null, metrics: [
      { label: "Báo cáo hôm nay", value: 3 }, { label: "Phân tích mã hôm nay", value: 2 }], details: [
      { kind: "report", name: "FPT.VN_2026-11-06_09-05-00.md", type: "research", ticker: "FPT.VN", basket: null, at: "09:05",
        href: "#/control?report=FPT.VN_2026-11-06_09-05-00.md" },
      { kind: "report", name: "evening 2026-11-06.md", type: "evening", ticker: null, basket: "VN30", at: null,
        href: "#/control?report=evening%202026-11-06.md" }] },
    { id: "trading", name: "Phòng Giao dịch", href: "#/", note: null, metrics: [
      { label: "Mã trong kế hoạch", value: 3 }, { label: "Mã đang giữ", value: 2 }, { label: "Lệnh mua hôm nay", value: 1 }], details: [
      { kind: "position", symbol: "TCB", held: true, shares: 433, price: 21650, action: "hold", buy_on: null,
        entry_zone: null, buy_today: false, href: "#/chart/TCB" },
      { kind: "position", symbol: "HDB", held: true, shares: 5, price: 22500, action: "buy", buy_on: 2,
        entry_zone: [21600, 22000], buy_today: true, href: "#/chart/HDB" },
      { kind: "position", symbol: "MWG", held: false, shares: null, price: null, action: null, buy_on: null,
        entry_zone: null, buy_today: false, href: "#/chart/MWG" }] },
    { id: "risk", name: "Phòng Rủi ro", href: "#/", note: null, metrics: [
      { label: "Cảnh báo hành động", value: 1 }, { label: "Cảnh báo theo dõi", value: 1 },
      { label: "Khóa lệnh (KILL)", value: false }], details: [
      { kind: "kill", on: false, href: "#/" },
      { kind: "alert", level: "action", symbol: "TCB", alert_kind: "to_sell", message: "theo kế hoạch cần bán", at: "13:14",
        href: "#/chart/TCB" },
      { kind: "alert", level: "watch", symbol: null, alert_kind: null, message: null, at: null, href: "#/" }] },
    { id: "account", name: "Phòng Tài khoản", href: "#/account", note: null, metrics: [
      { label: "Tổng tài sản", value: 11065919 }, { label: "Lãi/lỗ chưa chốt", value: -532809 },
      { label: "Hôm nay", value: -134850 }], details: [
      { kind: "totals", capital: 11065919, cash: 403969, stocks: 10661950, unrealized: -532809, day: -134850,
        source: "live", as_of: "2026-11-06T13:14", href: "#/account" },
      { kind: "holding", symbol: "HDB", shares: 5, cost: 21806, price: 22500, value: 112500, weight: 0.0102,
        unrealized_pct: 0.0318, href: "#/chart/HDB" },
      { kind: "holding", symbol: "TCB", shares: 433, cost: 22909, price: 21650, value: 9374450, weight: 0.8471,
        unrealized_pct: -0.055, href: "#/chart/TCB" }] },
    { id: "news", name: "Phòng Tin tức", href: "#/control", note: null, metrics: [
      { label: "Mã có tin hôm nay", value: 2 }, { label: "Mã có tâm lý hôm nay", value: 1 },
      { label: "Mã phân tích gần nhất", value: "FPT" }], details: [
      { kind: "analysis", ticker: "FPT.VN", symbol: "FPT", at: "09:05", report: "FPT.VN_2026-11-06_09-05-00.md",
        news: true, sentiment: true, rating: "buy", href: "#/control?report=FPT.VN_2026-11-06_09-05-00.md" }] },
    { id: "debate", name: "Phòng Bull & Bear", href: "#/control", note: null, metrics: [
      { label: "Phiên tranh luận", value: 2 }, { label: "Nghiêng Bull", value: 1 }, { label: "Trung lập", value: 0 },
      { label: "Nghiêng Bear", value: 1 }, { label: "Chưa rõ", value: 0 }], details: [
      { kind: "analysis", ticker: "FPT.VN", symbol: "FPT", at: "09:05", report: "FPT.VN_2026-11-06_09-05-00.md",
        bull: true, bear: true, rating: "buy", href: "#/control?report=FPT.VN_2026-11-06_09-05-00.md" }] },
  ],
  agents: [
    { id: "scan", name: "Quét giá", state: "running", detail: null },
    { id: "morning", name: "Phiên sáng", state: "ready", detail: null },
    { id: "evening", name: "Phiên tối", state: "ready", detail: null },
    { id: "collect", name: "Thu thập dữ liệu", state: "ready", detail: null },
    { id: "research", name: "Phân tích mã", state: "blocked", detail: "LLM timeout" },
    { id: "tcbs", name: "Đăng nhập TCBS", state: "ready", detail: null },
    { id: "docgraph", name: "DocGraph", state: "off", detail: null },
  ],
  attention: [{ level: "bad", text: "Lệnh research lỗi: LLM timeout", href: "#/control?section=run", title: "Mở Điều khiển: khối nút lệnh" }],
  activity: [
    { at: "13:14", text: "TCB: theo kế hoạch cần bán", href: "#/chart/TCB", title: "Mở biểu đồ TCB" },
    { at: "09:05", text: "Báo cáo research FPT", href: "#/control?section=run", title: "Mở Điều khiển: khối nút lệnh" },
  ],
  llm: { provider: "anthropic", deep: "claude-opus-5-5", quick: "claude-sonnet-5-5" },
  host: "127.0.0.1 · trên máy này",
  board: { as_of: "2026-11-06T13:14", kind: "live", rows: [
    { symbol: "HDB", shares: 5, price: 22500, ref: 22450, change: 50, change_pct: 22500 / 22450 - 1, cost: 21806,
      unrealized_pct: 0.0318, alert: false },
    { symbol: "MWG", shares: 100, price: 60000, ref: 60000, change: 0, change_pct: 0, cost: null,
      unrealized_pct: null, alert: false },
    { symbol: "TCB", shares: 433, price: 21650, ref: 21950, change: -300, change_pct: 21650 / 21950 - 1, cost: 22909,
      unrealized_pct: -0.055, alert: true },
  ] },
};

export const overview: Overview = {
  day: "2026-11-06", now: "2026-11-06T13:14:00+07:00",
  indices: {
    VNINDEX: { last: 1725.36, prev: 1740.73, change: -0.00883, kind: "live", as_of: "2026-11-06 13:14" },
    VN30: { last: 1846.39, prev: 1865.23, change: -0.0101, kind: "live", as_of: "2026-11-06 13:14" },
  },
  breadth: { above_ma50: 0.333, above_ma200: 0.233, up_20d: 0.533, foreign_net: -0.057 },
  width: { up: 0.33, down: 0.63, foreign_net: -0.026 },
  world: [{ symbol: "^GSPC", name: "S&P 500", kind: "index", close: 7353.73, change: -0.0436, change_5: -0.0268, change_20: -0.0556, date: "2026-11-05" }],
  plan: { ranked_on: "2026-11-03", stance: "defensive", exposure_pct: 30, target_pct: 90, triggers: { "1": null, cut: null } },
  rerank: [],
  alerts: [
    { at: "13:14", level: "watch", symbol: "TCB", kind: "to_sell", message: "theo kế hoạch cần bán (đang 84.7% vốn, mục tiêu 4.3%)." },
    { at: "10:49", level: "info", symbol: "HDB", kind: "in_zone", message: "giá 22,000 trong vùng mua 21,600-22,000." },
  ],
  account: { source: "live", as_of: "2026-11-06T13:14", ref_as_of: "2026-11-05", capital: 11065919, stocks: 10661950, cash: 403969,
    unrealized: -532809, unrealized_pct: -0.0476, day: -134850, if_sold: -559464, sell_costs: 26655,
    complete: true, book_error: "", message: "" },
  tiles: [
    { symbol: "TCB", held: true, price: 21650, ref: 21950, points: [["09:15", 21900], ["13:14", 21650]], kind: "live", as_of: "2026-11-06",
      stop: 20350, zone: null, cost: 22909, weight: 0.847, alert: true, action: "hold", buy_on: null, entry_zone: null },
    { symbol: "HDB", held: true, price: 22500, ref: 22450, points: [["09:15", 22400], ["13:14", 22500]], kind: "live", as_of: "2026-11-06",
      stop: null, zone: [21600, 22000], cost: 21806, weight: 0.0102, alert: false, action: "buy", buy_on: 2, entry_zone: [21600, 22000] },
  ],
  scan: { running: true, in_session: true, last_ok: "13:14", last_try: "13:14", next_at: "13:16", error: "",
    failures: 0, red: false, stale: false, no_session: false, book_error: "" },
  tcbs: { signed_in: true, expires_at: "2026-11-07T09:00", seconds_left: 70000, expired: false },
};

export const account: Account = {
  ...overview.account, fee_pct: 0.15, tax_pct: 0.1,
  rows: [
    { symbol: "TCB", shares: 433, available: 433, settling: 0, cost: 22909, price: 21650, ref: 21950, value: 9374450,
      day: -129900, unrealized: -545147, unrealized_pct: -0.055, weight: 0.8471, stop: 20350, at_stop: -1108047, zone: null },
    { symbol: "HDB", shares: 5, available: 5, settling: 0, cost: 21806, price: 22500, ref: 22450, value: 112500,
      day: 250, unrealized: 3470, unrealized_pct: 0.0318, weight: 0.0102, stop: null, at_stop: null, zone: [21600, 22000] },
  ],
};

export const status: Status = {
  scan: overview.scan, tcbs: overview.tcbs,
  docgraph: { configured: true, url: "http://127.0.0.1:8088" },
  collect: { day: "2026-11-06", at: "2026-11-06T16:34:18" },
};

export const chartData: ChartData = {
  symbol: "TCB",
  tf: "day",
  candles: [
    { t: "2026-11-05", o: 21900, h: 22050, l: 21800, c: 21950, v: 15000000 },
    { t: "2026-11-06", o: 21950, h: 22000, l: 21600, c: 21650, v: 18500000 },
  ],
  today: {
    candle: { t: "2026-11-06", o: 21950, h: 22000, l: 21600, c: 21650, v: 18500000 },
    points: [["09:15", 21900], ["13:14", 21650]],
    source: "scan",
  },
  levels: { entry_zone: [21600, 22000], stop: 20350, take_profit: 24000, cost: 22909 },
  real_trades: [
    { day: "2026-11-06", time: "10:30", side: "buy", price: 21800, shares: 100 },
  ],
  paper_trades: [
    { day: "2026-11-06", time: "11:00", side: "buy", price: 21750, shares: 50 },
  ],
  alerts: [
    { at: "13:14", level: "watch", symbol: "TCB", kind: "to_sell", message: "theo kế hoạch cần bán" },
  ],
  held: true,
  as_of: "2026-11-06",
  kind: "live",
};
