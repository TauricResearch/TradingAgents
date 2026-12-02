import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { OfficeData, Room } from "./api";
import { office } from "./fixtures";
import Office, { OfficeView } from "./Office";

const ROOMS = ["market", "strategy", "analysts", "trading", "risk", "account", "news", "debate"];

const clone = (): OfficeData => structuredClone(office);
const ok = (data: OfficeData) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(data) });
const failed = () => Promise.resolve({ ok: false, status: 500, json: () => Promise.resolve({}) });
const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

const room = (c: HTMLElement, id: string) => c.querySelector<HTMLElement>(`[data-room="${id}"]`)!;
/** The value shown beside ``label`` in a room. */
const figure = (c: HTMLElement, id: string, label: string) =>
  within(room(c, id)).getByText(label).nextElementSibling as HTMLElement;
const roomOrder = (c: HTMLElement) => [...c.querySelectorAll(".room")].map((r) => r.getAttribute("data-room"));
const priceCell = (c: HTMLElement, symbol: string) =>
  c.querySelector(`.board-table a[href="#/chart/${symbol}"]`)!.closest("tr")!.querySelector("td")!;

const reduceMotion = (matches: boolean) => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: matches && query.includes("reduced-motion"), media: query,
    addEventListener: () => {}, removeEventListener: () => {},
  }));
};

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("the eight rooms are links in the backend's order, with their names and desks", () => {
  const { container } = render(<OfficeView data={office} />);
  expect(roomOrder(container)).toEqual(ROOMS);
  for (const r of office.rooms) {
    const card = room(container, r.id);
    expect(card.tagName).toBe("A");
    expect(card).toHaveAttribute("href", `#/office?room=${r.id}`);
    expect(within(card).getByRole("heading", { level: 3 })).toHaveTextContent(r.name);
    expect([...card.querySelectorAll("dt")].map((d) => d.textContent)).toEqual(r.metrics.map((m) => m.label));
    const desks = card.querySelector(".room-foot > .desks")!;
    expect(desks).toHaveAttribute("aria-hidden", "true");
    expect(desks.querySelectorAll(".desk")).toHaveLength(3);
    for (const d of desks.querySelectorAll(".desk")) expect(d.querySelectorAll(".desk-screen")).toHaveLength(1);
    expect(desks.querySelector("a, button, [tabindex]")).toBeNull();
    expect(card.querySelector(".room-foot > .room-more")).toHaveTextContent("Xem chi tiết");
    expect(card.querySelector(".arrow")).toBeNull();
  }
  expect(screen.getByRole("heading", { level: 3, name: "Phòng Tin tức" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 3, name: "Phòng Bull & Bear" })).toBeInTheDocument();
});

test("room figures follow the room's format", () => {
  const { container } = render(<OfficeView data={office} />);
  const expectFigure = (id: string, label: string, text: string, cls = "") => {
    const dd = figure(container, id, label);
    expect(dd.textContent).toBe(text);
    expect(dd.className).toBe(cls);
  };
  expectFigure("market", "VNINDEX", "−0,88%", "down");
  expectFigure("market", "Tăng/giảm", "0.33/0.63");
  expectFigure("strategy", "Tỷ trọng CP", "30%");
  expectFigure("strategy", "Mục tiêu", "90%");
  expectFigure("strategy", "Xếp hạng ngày", "03/11");
  expectFigure("strategy", "Tín hiệu xếp lại", "0");
  expectFigure("risk", "Cảnh báo hành động", "1", "down");
  expectFigure("risk", "Cảnh báo theo dõi", "1");
  expectFigure("risk", "Khóa lệnh (KILL)", "Tắt", "flat");
  expectFigure("account", "Tổng tài sản", "11.065.919");
  expectFigure("account", "Lãi/lỗ chưa chốt", "−532.809", "down");
  expectFigure("news", "Mã có tin hôm nay", "2");
  expectFigure("news", "Mã phân tích gần nhất", "FPT");
  expectFigure("debate", "Nghiêng Bull", "1", "up");
  expectFigure("debate", "Nghiêng Bear", "1", "down");
  expectFigure("debate", "Trung lập", "0");
  const bar = room(container, "debate").querySelector(".lean-bar")!;
  expect(bar).toHaveAttribute("aria-hidden", "true");
  expect([...bar.children].map((s) => (s as HTMLElement).style.flexGrow)).toEqual(["1", "0", "1", "0"]);
});

test("unknown figures are dashes, KILL on is flagged, zero leans have no colour and notes show", () => {
  const data = clone();
  for (const r of data.rooms) {
    for (const m of r.metrics) m.value = typeof m.value === "number" && ["news", "debate"].includes(r.id) ? 0 : null;
  }
  data.rooms[4].metrics[2].value = true;
  data.rooms[1].note = "Chưa có kế hoạch";
  const { container } = render(<OfficeView data={data} />);
  expect(figure(container, "account", "Tổng tài sản").textContent).toBe("—");
  expect(figure(container, "news", "Mã phân tích gần nhất").textContent).toBe("—");
  expect(figure(container, "risk", "Khóa lệnh (KILL)")).toHaveTextContent("Bật");
  expect(figure(container, "risk", "Khóa lệnh (KILL)")).toHaveClass("down");
  expect(figure(container, "debate", "Nghiêng Bull").className).toBe("");
  expect(figure(container, "debate", "Nghiêng Bear").className).toBe("");
  expect(container.querySelector(".lean-bar")).toBeNull();
  expect(room(container, "strategy").querySelector(".room-note")).toHaveTextContent("Chưa có kế hoạch");
});

test("the tower shows its counts, and the running command only while one runs", () => {
  const { container, rerender } = render(<OfficeView data={office} />);
  expect(screen.getByRole("heading", { level: 1, name: "Văn phòng AI" })).toBeInTheDocument();
  expect(screen.getByText("Cập nhật lúc 13:14 ngày 06/11")).toBeInTheDocument();
  const tower = screen.getByRole("region", { name: "Trung tâm điều hành AI" });
  expect([...tower.querySelectorAll(".tower-stats > div")].map((d) => d.textContent))
    .toEqual(["Agent đang chạy1/7", "Cần chú ý1", "Cảnh báo hôm nay2", "Báo cáo hôm nay3"]);
  expect(container.querySelector(".tower-run")).toBeNull();

  const data = clone();
  data.tower.run = { status: "running", command: "morning", started_at: "2026-11-06T08:30:00", finished_at: null,
    error: null, report: null };
  rerender(<OfficeView data={data} />);
  expect(container.querySelector(".tower-run")).toHaveTextContent("Đang chạy: morning từ 08:30 ngày 06/11");
  data.tower.run = { ...data.tower.run, status: "done" };
  rerender(<OfficeView data={{ ...data }} />);
  expect(container.querySelector(".tower-run")).toBeNull();
});

test("each agent has its state's class and label, with the detail in the title", () => {
  const { container } = render(<OfficeView data={office} />);
  const rows = [...container.querySelectorAll("li.agent")];
  expect(rows).toHaveLength(7);
  expect(rows[0]).toHaveClass("state-running");
  expect(rows[0]).toHaveTextContent("Quét giáĐang chạy");
  expect(rows[0]).not.toHaveAttribute("title");
  expect(rows[1]).toHaveClass("state-ready");
  expect(rows[1]).toHaveTextContent("Sẵn sàng");
  expect(rows[4]).toHaveClass("state-blocked");
  expect(rows[4]).toHaveTextContent("Bị chặn");
  expect(rows[4]).toHaveAttribute("title", "LLM timeout");
  expect(rows[4].querySelector(".why")).toHaveTextContent("LLM timeout");
  expect(rows[6]).toHaveClass("state-off");
  expect(rows[6]).toHaveTextContent("Tắt");
});

test("attention entries are links told apart by level; none says so", () => {
  const data = clone();
  data.attention.push({ level: "warn", text: "HPG: thủng cắt lỗ", href: "#/chart/HPG", title: "Mở biểu đồ HPG" });
  const { rerender } = render(<OfficeView data={data} />);
  const box = screen.getByRole("region", { name: "Cần chú ý (2)" });
  const links = within(box).getAllByRole("link");
  expect(links[0]).toHaveClass("att-bad");
  expect(links[0]).toHaveAttribute("href", "#/control?section=run");
  expect(links[0]).toHaveAttribute("title", "Mở Điều khiển: khối nút lệnh");
  expect(links[0]).toHaveTextContent("Nghiêm trọng: Lệnh research lỗi: LLM timeout");
  expect(links[1]).toHaveClass("att-warn");
  expect(links[1]).toHaveAttribute("href", "#/chart/HPG");
  expect(links[1]).toHaveAttribute("title", "Mở biểu đồ HPG");
  rerender(<OfficeView data={{ ...data, attention: [] }} />);
  expect(screen.getByRole("region", { name: "Cần chú ý" })).toHaveTextContent("✓ Không có gì cần chú ý");
});

test("the ticker lists time and text as links, standing still below four entries", () => {
  const { container } = render(<OfficeView data={office} />);
  const ticker = screen.getByRole("region", { name: "Đang diễn ra" });
  const links = within(ticker).getAllByRole("link");
  expect(links.map((a) => a.textContent)).toEqual(["13:14 · TCB: theo kế hoạch cần bán", "09:05 · Báo cáo research FPT"]);
  expect(links[0]).toHaveAttribute("href", "#/chart/TCB");
  expect(links[0]).toHaveAttribute("title", "13:14 · TCB: theo kế hoạch cần bán — Mở biểu đồ TCB");
  expect(within(ticker).queryByRole("button")).toBeNull();
  expect(container.querySelector(".dup")).toBeNull();
});

const busy = () => {
  const data = clone();
  data.activity = [
    { at: "2026-11-06T10:41:07", text: "Bắt đầu lệnh collect", href: null },
    ...office.activity, { at: "08:30", text: "Báo cáo sáng VN30", href: "#/control", title: "" },
  ];
  return data;
};

test("from four entries the ticker runs with a hidden copy and can be paused", () => {
  const { container } = render(<OfficeView data={busy()} />);
  const ticker = container.querySelector(".ticker")!;
  expect(ticker).toHaveClass("running");
  expect(ticker.querySelectorAll("li")).toHaveLength(8);
  const copies = [...ticker.querySelectorAll("li.dup")];
  expect(copies).toHaveLength(4);
  for (const li of copies) expect(li).toHaveAttribute("aria-hidden", "true");
  for (const a of ticker.querySelectorAll(".dup a")) expect(a).toHaveAttribute("tabindex", "-1");
  expect(ticker.querySelector("li")!.textContent).toBe("10:41 · Bắt đầu lệnh collect");
  expect(ticker.querySelector("li")!.querySelector("a")).toBeNull();
  const pause = screen.getByRole("button", { name: "Tạm dừng dải tin" });
  expect(pause).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(pause);
  expect(ticker).toHaveClass("paused");
  expect(screen.getByRole("button", { name: "Chạy dải tin" })).toHaveAttribute("aria-pressed", "true");
});

test("with reduced motion the ticker has no copy and no pause button", () => {
  reduceMotion(true);
  const { container } = render(<OfficeView data={busy()} />);
  expect(container.querySelector(".ticker")).not.toHaveClass("running");
  expect(container.querySelectorAll(".ticker li")).toHaveLength(4);
  expect(screen.queryByRole("button", { name: "Tạm dừng dải tin" })).toBeNull();
});

test("an empty ticker says there is nothing yet", () => {
  render(<OfficeView data={{ ...office, activity: [] }} />);
  expect(screen.getByRole("region", { name: "Đang diễn ra" })).toHaveTextContent("Chưa có hoạt động hôm nay");
});

test("the parts and headings keep their order, with the board and the rooms on the floor", () => {
  const { container } = render(<OfficeView data={office} />);
  expect([...container.querySelector(".office")!.children].map((e) => e.classList[0]))
    .toEqual(["attention", "tower", "agents", "office-floor", "ticker"]);
  expect([...container.querySelector(".office-floor")!.children].map((e) => e.className)).toEqual(["board", "rooms"]);
  expect(screen.getAllByRole("heading").map((h) => `${h.tagName} ${h.textContent}`)).toEqual([
    "H1 Văn phòng AI", "H2 Cần chú ý (1)", "H2 Trung tâm điều hành AI", "H2 Agent", "H2 Bảng giá danh mục",
    ...office.rooms.map((r) => `H3 ${r.name}`), "H2 Đang diễn ra",
  ]);
  expect(container.querySelector("[aria-live]")).toBeNull();
});

test("the view starts in 3D, toggles with the button and is remembered", () => {
  const { container, unmount } = render(<OfficeView data={office} />);
  const root = () => document.querySelector(".office")!;
  expect(root()).toHaveClass("office-3d");
  const before = container.querySelector(".office")!.innerHTML;
  const button = screen.getByRole("button", { name: "Chế độ xem: 3D. Bấm để chuyển sang Phẳng" });
  expect(button).toHaveAttribute("aria-pressed", "true");
  expect(button).toHaveClass("view-toggle");
  expect(button).toHaveTextContent("Phẳng");

  fireEvent.click(button);
  expect(root()).toHaveClass("office-flat");
  expect(root()).not.toHaveClass("office-3d");
  expect(localStorage.getItem("office-view")).toBe("flat");
  expect(button).toHaveAccessibleName("Chế độ xem: Phẳng. Bấm để chuyển sang 3D");
  expect(button).toHaveAttribute("aria-pressed", "false");
  expect(button).toHaveTextContent("3D");
  // the same content in the same order: only the root's class differs
  expect(root().innerHTML).toBe(before);
  expect(roomOrder(container)).toEqual(ROOMS);

  unmount();
  render(<OfficeView data={office} />);
  expect(root()).toHaveClass("office-flat");
  fireEvent.click(screen.getByRole("button", { name: /Chế độ xem/ }));
  expect(root()).toHaveClass("office-3d");
  expect(localStorage.getItem("office-view")).toBe("3d");
});

test.each(["3d", "tilted", ""])("a stored view of %j gives 3D, without writing", (stored) => {
  localStorage.setItem("office-view", stored);
  const { container } = render(<OfficeView data={office} />);
  expect(container.querySelector(".office")).toHaveClass("office-3d");
  expect(localStorage.getItem("office-view")).toBe(stored);
});

test("blocked storage gives 3D and the toggle still works", () => {
  vi.stubGlobal("localStorage", {
    getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); }, clear: () => {},
  });
  const { container } = render(<OfficeView data={office} />);
  expect(container.querySelector(".office")).toHaveClass("office-3d");
  fireEvent.click(screen.getByRole("button", { name: /Chế độ xem/ }));
  expect(container.querySelector(".office")).toHaveClass("office-flat");
});

test("a room with a long name, label and value keeps every string whole", () => {
  const long: Room = {
    id: "strategy", href: "#/control", note: "Chưa có phân tích hôm nay cho 12 mã trong kế hoạch, lần chạy gần nhất bị lỗi",
    name: "Phòng Chiến lược, Phân bổ tỷ trọng và Xếp hạng mở rộng toàn thị trường",
    metrics: [
      { label: "Tăng/giảm toàn thị trường hôm nay (HOSE + HNX + UPCoM)", value: "GIAMTYTRONGCOPHIEUXUONG40PHANTRAMNGAYMAI" },
    ],
    details: [],
  };
  const { container } = render(<OfficeView data={{ ...office, rooms: [long] }} />);
  const card = room(container, "strategy");
  for (const text of [long.name, long.note!, long.metrics[0].label, long.metrics[0].value as string]) {
    const whole = within(card).queryByText(text) ?? within(card).queryByTitle(text);
    expect(whole).not.toBeNull();
  }
});

test("three entries stand still; the fourth starts the ticker", () => {
  const data = busy();
  const three = render(<OfficeView data={{ ...data, activity: data.activity.slice(0, 3) }} />);
  expect(three.container.querySelector(".ticker")).not.toHaveClass("running");
  expect(three.container.querySelectorAll(".ticker li")).toHaveLength(3);
  expect(screen.queryByRole("button", { name: /dải tin/ })).toBeNull();
  three.unmount();
  const four = render(<OfficeView data={data} />);
  expect(four.container.querySelector(".ticker")).toHaveClass("running");
});

test("positive and unknown money and index figures keep the format of format.ts", () => {
  const data = clone();
  const set = (id: string, label: string, value: number | null) => {
    data.rooms.find((r) => r.id === id)!.metrics.find((m) => m.label === label)!.value = value;
  };
  set("account", "Hôm nay", 1_250_000);
  set("market", "VNINDEX", 0.0084);
  set("market", "VN30", null);
  const { container } = render(<OfficeView data={data} />);
  expect(figure(container, "account", "Hôm nay").textContent).toBe("+1.250.000");
  expect(figure(container, "account", "Hôm nay")).toHaveClass("up");
  expect(figure(container, "market", "VNINDEX").textContent).toBe("+0,84%");
  expect(figure(container, "market", "VNINDEX")).toHaveClass("up");
  expect(figure(container, "market", "VN30").textContent).toBe("—");
});

describe("loading", () => {
  const visibility = (state: string) => vi.spyOn(document, "visibilityState", "get").mockReturnValue(state as DocumentVisibilityState);

  test("loads on mount, then every 10 s while visible, and stops on unmount", async () => {
    vi.useFakeTimers();
    const seen = visibility("visible");
    const fetch = vi.fn(() => ok(office));
    vi.stubGlobal("fetch", fetch);
    const { unmount } = render(<Office />);
    expect(screen.getByRole("status")).toHaveTextContent("Đang tải…");
    expect(screen.queryByRole("button", { name: /Chế độ xem/ })).toBeNull();
    await tick(0);
    expect(fetch).toHaveBeenCalledWith("/api/office");
    expect(screen.queryByText("Đang tải…")).toBeNull();
    await tick(9_999);
    expect(fetch).toHaveBeenCalledTimes(1);
    await tick(1);
    expect(fetch).toHaveBeenCalledTimes(2);
    seen.mockReturnValue("hidden");
    await tick(30_000);
    expect(fetch).toHaveBeenCalledTimes(2);
    seen.mockReturnValue("visible");
    await tick(10_000);
    expect(fetch).toHaveBeenCalledTimes(3);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
    await tick(60_000);
    expect(fetch).toHaveBeenCalledTimes(3);
  });

  test("a failed first load alerts until a later one succeeds", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn().mockImplementationOnce(failed).mockImplementation(() => ok(office)));
    render(<Office />);
    await tick(0);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Không tải được văn phòng: /api/office: 500. Đang thử lại mỗi 10 giây.");
    expect(screen.queryByText("Đang tải…")).toBeNull();
    expect(screen.queryByRole("button", { name: /Chế độ xem/ })).toBeNull();
    await tick(10_000);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("region", { name: "Bảng giá danh mục" })).toBeInTheDocument();
  });

  test("a later failure keeps the old data under a stale note, which the next success removes", async () => {
    vi.useFakeTimers();
    const next = clone();
    next.board.rows[0].price = 22600;
    const fetch = vi.fn().mockImplementationOnce(() => ok(office)).mockImplementationOnce(failed)
      .mockImplementation(() => ok(next));
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<Office />);
    await tick(0);
    await tick(10_000);
    expect(screen.getByRole("status")).toHaveTextContent("Số liệu có thể đã cũ — lần tải được cuối lúc 13:14.");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(roomOrder(container)).toEqual(ROOMS);
    expect(priceCell(container, "HDB")).toHaveTextContent("22.500");
    expect(container.querySelector(".flash-up, .flash-down")).toBeNull();
    await tick(10_000);
    expect(screen.queryByRole("status")).toBeNull();
    // compared with the last load that succeeded
    expect(priceCell(container, "HDB")).toHaveClass("flash-up");
  });

  test("a price that moved flashes for 1.5 s; the first load, new and unmoved listings do not", async () => {
    vi.useFakeTimers();
    const next = clone();
    next.board.rows[0].price = 22600;                      // HDB up
    next.board.rows[2].price = 21600;                      // TCB down; MWG unmoved
    next.board.rows.push({ ...next.board.rows[0], symbol: "VNM" });
    vi.stubGlobal("fetch", vi.fn().mockImplementationOnce(() => ok(office)).mockImplementation(() => ok(next)));
    const { container, unmount } = render(<Office />);
    await tick(0);
    expect(container.querySelector(".flash-up, .flash-down")).toBeNull();
    await tick(10_000);
    expect(priceCell(container, "HDB")).toHaveClass("px-up", "flash-up");
    expect(priceCell(container, "TCB")).toHaveClass("flash-down");
    expect(priceCell(container, "MWG").className).toBe("px-ref");
    expect(priceCell(container, "VNM").className).not.toContain("flash");
    await tick(1_499);
    expect(container.querySelectorAll(".flash-up, .flash-down")).toHaveLength(2);
    await tick(1);
    expect(container.querySelector(".flash-up, .flash-down")).toBeNull();
    await tick(8_500);                                     // the same prices again
    expect(container.querySelector(".flash-up, .flash-down")).toBeNull();
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  test("unmounting during a flash leaves no timer", async () => {
    vi.useFakeTimers();
    const next = clone();
    next.board.rows[0].price = 22600;
    vi.stubGlobal("fetch", vi.fn().mockImplementationOnce(() => ok(office)).mockImplementation(() => ok(next)));
    const { unmount } = render(<Office />);
    await tick(0);
    await tick(10_000);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});

test("AC-17 an attention entry without a title has no title attribute", () => {
  const data = clone();
  data.attention = [{ level: "warn", text: "Thiếu", href: "#/" } as OfficeData["attention"][number]];
  render(<OfficeView data={data} />);
  expect(within(screen.getByRole("region", { name: "Cần chú ý (1)" })).getByRole("link")).not.toHaveAttribute("title");
});

test("AC-18/19 ticker titles join the destination, also on the copy; null href stays a span", () => {
  const { container } = render(<OfficeView data={busy()} />);
  const ticker = container.querySelector(".ticker")!;
  const titles = [...ticker.querySelectorAll("li")].map((li) => (li.querySelector("a, span:not(.t)") as HTMLElement).getAttribute("title"));
  expect(titles).toEqual([
    "10:41 · Bắt đầu lệnh collect",
    "13:14 · TCB: theo kế hoạch cần bán — Mở biểu đồ TCB",
    "09:05 · Báo cáo research FPT — Mở Điều khiển: khối nút lệnh",
    "08:30 · Báo cáo sáng VN30",
    "10:41 · Bắt đầu lệnh collect",
    "13:14 · TCB: theo kế hoạch cần bán — Mở biểu đồ TCB",
    "09:05 · Báo cáo research FPT — Mở Điều khiển: khối nút lệnh",
    "08:30 · Báo cáo sáng VN30",
  ]);
  expect(ticker.querySelector("li")!.querySelector("a")).toBeNull();
  for (const a of ticker.querySelectorAll(".dup a")) {
    expect(a).toHaveAttribute("tabindex", "-1");
    expect(a.closest("li")).toHaveAttribute("aria-hidden", "true");
  }
});

describe("AC-20 attention links open room panels", () => {
  afterEach(() => { window.location.hash = ""; });
  test.each([["risk", "Phòng Rủi ro"], ["market", "Phòng Thị trường"]])("room=%s", async (id, name) => {
    window.location.hash = "#/office";
    const data = clone();
    data.attention = [{ level: "bad", text: "Vào phòng", href: `#/office?room=${id}`, title: `Mở bảng ${name}` }];
    vi.stubGlobal("fetch", vi.fn(() => ok(data)));
    render(<Office />);
    fireEvent.click(await screen.findByRole("link", { name: /Vào phòng/ }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(name);
    expect(window.location.hash).toBe(`#/office?room=${id}`);
  });
});

test("AC-17/18 empty or null titles never print undefined or null", () => {
  const data = clone();
  data.attention = [{ level: "warn", text: "Vắng", href: "#/", title: "" }];
  data.activity = [{ at: "10:00", text: "Mục A", href: "#/control", title: null }, { at: "10:01", text: "Mục B", href: null, title: "Mở X" }];
  const { container } = render(<OfficeView data={data} />);
  expect(within(screen.getByRole("region", { name: "Cần chú ý (1)" })).getByRole("link")).not.toHaveAttribute("title");
  expect(container.querySelector(".ticker a")).toHaveAttribute("title", "10:00 · Mục A");
  const span = container.querySelector(".ticker li:nth-child(2) span:not(.t)")!;
  expect(span).toHaveAttribute("title", "10:01 · Mục B — Mở X");
});
