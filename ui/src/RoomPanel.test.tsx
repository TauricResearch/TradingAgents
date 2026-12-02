import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { OfficeData, RoomDetail } from "./api";
import { office } from "./fixtures";
import { OfficeView } from "./Office";
import { detailText, ROOM_OPEN } from "./RoomPanel";

const clone = (): OfficeData => structuredClone(office);
const IDS = office.rooms.map((r) => r.id);

const setHash = async (hash: string) => {
  await act(async () => {
    window.location.hash = hash;
    await new Promise((r) => setTimeout(r, 20));
  });
};
const dialog = () => screen.queryByRole("dialog");
const card = (id: string) => document.querySelector<HTMLElement>(`.room[data-room="${id}"]`)!;

beforeEach(async () => {
  localStorage.clear();
  await setHash("");
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

test("a card click opens the dialog with the room's name and keeps the screen (AC-1, AC-2, AC-4)", async () => {
  render(<OfficeView data={clone()} />);
  expect(dialog()).toBeNull();
  expect(card("risk")).toHaveAttribute("href", "#/office?room=risk");
  await userEvent.click(card("risk"));
  await waitFor(() => expect(dialog()).toBeInTheDocument());
  expect(window.location.hash).toBe("#/office?room=risk");
  const d = dialog()!;
  expect(d).toHaveAttribute("aria-modal", "true");
  expect(d).toHaveAccessibleName("Phòng Rủi ro");
  expect(d.parentElement!.parentElement).toBe(document.body);
  expect(card("risk")).toHaveClass("room-open");
  expect(card("market")).not.toHaveClass("room-open");
  expect(within(d).getByRole("button", { name: "Đóng" })).toHaveTextContent("✕");
  expect(within(d).getByText(/Cập nhật lúc/)).toBeInTheDocument();
});

test("a direct URL opens after the data is there; bad ids open nothing and leave the hash (AC-5)", async () => {
  await setHash("#/office?room=market");
  const { rerender } = render(<OfficeView data={null} />);
  expect(dialog()).toBeNull();
  rerender(<OfficeView data={clone()} />);
  expect(dialog()).toHaveAccessibleName("Phòng Thị trường");
  cleanup();
  for (const bad of ["", "Risk", "nope"]) {
    await setHash(`#/office?room=${bad}`);
    render(<OfficeView data={clone()} />);
    expect(dialog()).toBeNull();
    expect(window.location.hash).toBe(`#/office?room=${bad}`);
    cleanup();
  }
  await setHash("#/office?room=risk&room=market");
  render(<OfficeView data={clone()} />);
  expect(dialog()).toHaveAccessibleName("Phòng Rủi ro");
});

test("changing room switches the same single dialog and the focus follows (AC-6)", async () => {
  await setHash("#/office?room=risk");
  render(<OfficeView data={clone()} />);
  const first = dialog();
  await setHash("#/office?room=market");
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  expect(dialog()).toBe(first);
  expect(dialog()).toHaveAccessibleName("Phòng Thị trường");
  expect(document.activeElement).toHaveAttribute("id", "room-panel-h");
});

test("metrics, note, items and the single open link; one list item per detail (AC-7, AC-9, AC-14)", async () => {
  for (const id of IDS) {
    await setHash(`#/office?room=${id}`);
    const data = clone();
    const r = data.rooms.find((x) => x.id === id)!;
    r.note = "ghi chú thử";
    render(<OfficeView data={data} />);
    const d = dialog()!;
    expect(d.querySelectorAll("dl.metrics dt")).toHaveLength(r.metrics.length);
    expect(d.querySelector("p.room-note")).toHaveTextContent("ghi chú thử");
    if (r.details.length) {
      expect(within(d).getByRole("heading", { level: 3 })).toHaveTextContent(`Mục (${r.details.length})`);
      const hrefs = [...d.querySelectorAll("ul.room-items > li > a.room-item")].map((a) => a.getAttribute("href"));
      expect(hrefs).toEqual(r.details.map((x) => x.href));
      expect(d.querySelector("ul.room-items")).toHaveAccessibleName(`Mục (${r.details.length})`);
    }
    const open = d.querySelectorAll("a.room-panel-open");
    expect(open).toHaveLength(1);
    expect(open[0]).toHaveAttribute("href", ROOM_OPEN[r.id].href);
    expect(open[0]).toHaveTextContent(`Mở ${ROOM_OPEN[r.id].screen}`);
    expect(d.querySelector(".room-panel-body")!.contains(open[0])).toBe(false);
    cleanup();
  }
  expect(ROOM_OPEN.risk).toEqual({ href: "#/?section=alerts", screen: "Dashboard" });
  expect(ROOM_OPEN.analysts).toEqual({ href: "#/control?section=reports", screen: "Điều khiển" });
  expect(ROOM_OPEN.account).toEqual({ href: "#/account", screen: "Tài khoản" });
});

test("a room without items says so, without a list or 'Mục (0)' (AC-11)", async () => {
  await setHash("#/office?room=news");
  const data = clone();
  data.rooms.find((r) => r.id === "news")!.details = [];
  render(<OfficeView data={data} />);
  const d = dialog()!;
  expect(d.querySelector("ul")).toBeNull();
  expect(d).not.toHaveTextContent("Mục (0)");
  expect(d.querySelector("p.room-items-empty")).toHaveTextContent("Chưa có mục nào");
});

test("all 14 kinds read well and never print null, undefined or NaN (AC-10)", () => {
  const nulls = {
    index: { kind: "index", code: "VN30", last: null, change: null, as_of: null, href: "#/" },
    width: { kind: "width", up: null, down: null, listings: null, href: "#/" },
    breadth: { kind: "breadth", above_ma50: null, above_ma200: null, up_20d: null, href: "#/" },
    foreign: { kind: "foreign", net: null, source: null, href: "#/" },
    stance: { kind: "stance", stance: null, exposure_pct: null, target_pct: null, ranked_on: null, href: "#/" },
    pick: { kind: "pick", symbol: "HDB", held: false, action: null, buy_on: null, entry_zone: null, stop: null, href: "#/" },
    rerank: { kind: "rerank", text: "x", href: "#/" },
    report: { kind: "report", name: "a.md", type: null, ticker: null, basket: null, at: null, href: "#/" },
    position: { kind: "position", symbol: "MWG", held: false, shares: null, price: null, action: null, buy_on: null,
      entry_zone: null, buy_today: false, href: "#/" },
    kill: { kind: "kill", on: true, href: "#/" },
    alert: { kind: "alert", level: "watch", symbol: null, alert_kind: null, message: null, at: null, href: "#/" },
    totals: { kind: "totals", capital: null, cash: null, stocks: null, unrealized: null, day: null, source: null,
      as_of: null, href: "#/" },
    holding: { kind: "holding", symbol: "TCB", shares: null, cost: null, price: null, value: null, weight: null,
      unrealized_pct: null, href: "#/" },
    analysis: { kind: "analysis", ticker: "FPT.VN", symbol: "FPT", at: null, report: "r", rating: null, href: "#/" },
  } as unknown as Record<string, RoomDetail>;
  expect(Object.keys(nulls)).toHaveLength(14);
  const all = [...Object.values(nulls), ...office.rooms.flatMap((r) => r.details)];
  for (const d of all) {
    const t = detailText(d);
    expect([t.kind, t.main, t.value].join(" ")).not.toMatch(/null|undefined|NaN/);
  }
  expect(detailText(office.rooms[0].details[0])).toMatchObject({ kind: "Chỉ số", main: "VNINDEX", value: "1.725,36 · −0,88%" });
  expect(detailText(office.rooms[0].details[3]).value).toBe("33% · 23% · 53%");
  expect(detailText(nulls.kill)).toMatchObject({ main: "Bật", cls: "down strong" });
  expect(detailText(nulls.alert)).toMatchObject({ kind: "Cảnh báo · Theo dõi", main: "—", lvl: "lvl-watch" });
  expect(detailText(nulls.position).value).toBe("Trong kế hoạch");
});

test("40 items are all there inside the scrolling body (AC-12)", async () => {
  await setHash("#/office?room=analysts");
  const data = clone();
  const r = data.rooms.find((x) => x.id === "analysts")!;
  const base = r.details[0];
  r.details = Array.from({ length: 40 }, (_, i) => ({ ...base, href: `#/control?report=${i}` }) as RoomDetail);
  render(<OfficeView data={data} />);
  const d = dialog()!;
  expect(d.querySelectorAll("a.room-item")).toHaveLength(40);
  expect(d.querySelector(".room-panel-body")!.contains(d.querySelector(".room-items"))).toBe(true);
  expect(d.querySelector(".room-panel-head")!.contains(screen.getByRole("button", { name: "Đóng" }))).toBe(true);
});

test("✕, Escape and the scrim close by history.back after a card click; focus returns to the card (AC-15, AC-20)", async () => {
  for (const how of ["x", "esc", "scrim"] as const) {
    render(<OfficeView data={clone()} />);
    await userEvent.click(card("risk"));
    await waitFor(() => expect(dialog()).toBeInTheDocument());
    const back = vi.spyOn(history, "back");
    if (how === "x") await userEvent.click(screen.getByRole("button", { name: "Đóng" }));
    if (how === "esc") await userEvent.keyboard("{Escape}");
    if (how === "scrim") await userEvent.click(screen.getByTestId("room-panel-scrim"));
    expect(back).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(dialog()).toBeNull());
    expect(document.activeElement).toBe(card("risk"));
    back.mockRestore();
    cleanup();
    await setHash("");
  }
});

test("opened from the URL, closing replaces the hash with #/office (AC-15)", async () => {
  await setHash("#/office?room=trading");
  render(<OfficeView data={clone()} />);
  const back = vi.spyOn(history, "back");
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(dialog()).toBeNull());
  expect(back).not.toHaveBeenCalled();
  expect(window.location.hash).toBe("#/office");
  expect(document.activeElement).toBe(card("trading"));
});

test("clicks inside the panel do not close it; Escape with no panel does nothing (AC-4)", async () => {
  render(<OfficeView data={clone()} />);
  const before = window.location.hash;
  await userEvent.keyboard("{Escape}");
  expect(window.location.hash).toBe(before);
  await setHash("#/office?room=risk");
  await userEvent.click(document.getElementById("room-panel-h")!);
  await userEvent.click(dialog()!.querySelector("dl")!);
  expect(dialog()).toBeInTheDocument();
});

test("Back closes through hashchange and Forward reopens (AC-16)", async () => {
  render(<OfficeView data={clone()} />);
  await userEvent.click(card("market"));
  await waitFor(() => expect(dialog()).toBeInTheDocument());
  act(() => history.back());
  await waitFor(() => expect(dialog()).toBeNull());
  expect(document.activeElement).toBe(card("market"));
  act(() => history.forward());
  await waitFor(() => expect(dialog()).toHaveAccessibleName("Phòng Thị trường"));
});

test("the item links are plain links the panel leaves alone (AC-17)", async () => {
  await setHash("#/office?room=risk");
  render(<OfficeView data={clone()} />);
  const link = dialog()!.querySelector("a.room-item")!;
  expect(link.getAttribute("href")).toMatch(/^#\//);
  expect(fireEvent.click(link)).toBe(true);
  expect(dialog()!.querySelectorAll("button")).toHaveLength(1);
});

test("focus goes to the heading, Tab cycles inside and the rest of the page is inert (AC-21, AC-22, AC-23)", async () => {
  const { container } = render(<OfficeView data={clone()} />);
  await userEvent.click(card("risk"));
  await waitFor(() => expect(dialog()).toBeInTheDocument());
  expect(document.activeElement).toBe(document.getElementById("room-panel-h"));
  expect(container).toHaveAttribute("inert");
  expect(document.documentElement.style.overflow).toBe("hidden");
  const close = screen.getByRole("button", { name: "Đóng" });
  const open = dialog()!.querySelector<HTMLElement>("a.room-panel-open")!;
  await userEvent.tab({ shift: true });
  expect(document.activeElement).toBe(open);
  await userEvent.tab();
  expect(document.activeElement).toBe(close);
  await userEvent.tab({ shift: true });
  expect(document.activeElement).toBe(open);
  await userEvent.tab();
  expect(document.activeElement).toBe(close);
  await userEvent.tab();
  expect(document.activeElement).toHaveClass("room-item");
  await userEvent.keyboard("{Escape}");
  await waitFor(() => expect(dialog()).toBeNull());
  expect(container).not.toHaveAttribute("inert");
  expect(document.documentElement.style.overflow).toBe("");
});

test("with no items Tab cycles between ✕ and the open link (AC-22)", async () => {
  await setHash("#/office?room=news");
  const data = clone();
  data.rooms.find((r) => r.id === "news")!.details = [];
  render(<OfficeView data={data} />);
  const close = screen.getByRole("button", { name: "Đóng" });
  await userEvent.tab();
  expect(document.activeElement).toBe(close);
  await userEvent.tab();
  expect(document.activeElement).toHaveClass("room-panel-open");
  await userEvent.tab();
  expect(document.activeElement).toBe(close);
});

test("a data refresh updates in place and keeps the focus; a failed reload shows the stale banner (AC-24, AC-25)", async () => {
  await setHash("#/office?room=risk");
  const { rerender } = render(<OfficeView data={clone()} />);
  const d = dialog()!;
  d.querySelector<HTMLElement>("a.room-item")!.focus();
  const next = clone();
  next.now = "2026-11-06T13:24:07";
  next.rooms.find((r) => r.id === "risk")!.metrics[0].value = 99;
  rerender(<OfficeView data={next} />);
  expect(dialog()).toBe(d);
  expect(d).toHaveTextContent("99");
  expect(document.activeElement).toBe(d.querySelector("a.room-item"));
  expect(window.location.hash).toBe("#/office?room=risk");
  rerender(<OfficeView data={next} error="lỗi" />);
  expect(within(d).getByRole("status")).toHaveTextContent("Số liệu có thể đã cũ — lần tải được cuối lúc 13:24.");
  expect(d).toHaveTextContent("99");
});

test("when the open room leaves the data the panel closes and the title is focused (AC-26)", async () => {
  await setHash("#/office?room=risk");
  const { rerender } = render(<OfficeView data={clone()} />);
  const next = clone();
  next.rooms = next.rooms.filter((r) => r.id !== "risk");
  rerender(<OfficeView data={next} />);
  await waitFor(() => expect(window.location.hash).toBe("#/office"));
  expect(dialog()).toBeNull();
  expect(document.activeElement).toBe(document.querySelector(".office-title"));
});

test("switching 3D and Flat keeps the panel (AC-28)", async () => {
  await setHash("#/office?room=risk");
  render(<OfficeView data={clone()} />);
  const d = dialog()!;
  act(() => { document.querySelector<HTMLElement>(".view-toggle")!.click(); });
  expect(dialog()).toBe(d);
});
