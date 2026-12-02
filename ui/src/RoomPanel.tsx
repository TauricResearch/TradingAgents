import { useEffect, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import type { OfficeData, Room, RoomDetail, RoomId } from "./api";
import { idx, pct, pctTone, share, stamp, tone, vnd } from "./format";
import { clock, figure, LeanBar } from "./Office";

/** Where each room's "Mở …" button goes: the block of the screen that holds the room's figures. */
export const ROOM_OPEN: Record<RoomId, { href: string; screen: string }> = {
  market: { href: "#/?section=market", screen: "Dashboard" },
  strategy: { href: "#/control?filter=ranking", screen: "Điều khiển" },
  analysts: { href: "#/control?section=reports", screen: "Điều khiển" },
  trading: { href: "#/?section=holdings", screen: "Dashboard" },
  risk: { href: "#/?section=alerts", screen: "Dashboard" },
  account: { href: "#/account", screen: "Tài khoản" },
  news: { href: "#/control?filter=research", screen: "Điều khiển" },
  debate: { href: "#/control?filter=research", screen: "Điều khiển" },
};

type Item = { kind: string; main: string; value?: string; cls?: string; valueCls?: string; lvl?: string };

const at = (v: string | null) => (v == null ? undefined : (/\d{2}:\d{2}/.exec(v)?.[0] ?? v));
const n = (v: number | null) => (v == null || Number.isNaN(v) ? "—" : String(v));

/** The words of one item, for every kind of detail. Missing values show as "—", never as null or NaN. */
export function detailText(d: RoomDetail): Item {
  switch (d.kind) {
    case "index":
      return { kind: "Chỉ số", main: d.code, value: `${idx(d.last)} · ${pct(d.change)}`, valueCls: pctTone(d.change) };
    case "width":
      return { kind: "Độ rộng", main: "Tăng/giảm", value: `${n(d.up)} tăng · ${n(d.down)} giảm` };
    case "breadth":
      return {
        kind: "Sức khỏe rổ", main: "MA50 · MA200 · tăng 20 phiên",
        value: `${share(d.above_ma50, 0)} · ${share(d.above_ma200, 0)} · ${share(d.up_20d, 0)}`,
      };
    case "foreign":
      return {
        kind: "Khối ngoại", main: "Mua/bán ròng",
        value: d.net == null ? "—" : `${pct(d.net, 1)} khối lượng`, valueCls: tone(d.net),
      };
    case "stance":
      return { kind: "Quan điểm", main: d.stance ?? "—" };
    case "pick":
      return { kind: "Mã chọn", main: d.symbol, value: d.held ? "Đang giữ" : undefined };
    case "position":
      return {
        kind: "Vị thế", main: d.symbol,
        value: d.held ? (d.shares != null ? `${vnd(d.shares)} cp` : "Đang giữ") : "Trong kế hoạch",
      };
    case "holding":
      return { kind: "Đang giữ", main: d.symbol, value: pct(d.unrealized_pct), valueCls: pctTone(d.unrealized_pct) };
    case "rerank":
      return { kind: "Xếp lại", main: d.text };
    case "report":
      return { kind: "Báo cáo", main: d.name, value: at(d.at) };
    case "kill":
      return { kind: "Khóa lệnh (KILL)", main: d.on ? "Bật" : "Tắt", cls: d.on ? "down strong" : "flat" };
    case "alert":
      return {
        kind: `Cảnh báo · ${d.level === "action" ? "Hành động" : "Theo dõi"}`,
        main: d.symbol ? `${d.symbol} · ${d.message ?? "—"}` : (d.message ?? "—"),
        value: at(d.at), lvl: d.level === "action" ? "lvl-action" : "lvl-watch",
      };
    case "totals":
      return { kind: "Tổng tài sản", main: "Vốn", value: vnd(d.capital) };
    case "analysis":
      return { kind: "Phân tích", main: d.ticker, value: at(d.at) };
  }
}

const FOCUSABLE = "a[href], button:not([disabled])";

type Props = { room: Room; data: OfficeData; stale: boolean; onClose: () => void };

export default function RoomPanel({ room, data, stale, onClose }: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const lastId = useRef(room.id);
  lastId.current = room.id;
  const close = useRef(onClose);
  close.current = onClose;

  // focus the heading when the panel opens or switches room, never on a data refresh
  useEffect(() => { heading.current?.focus(); }, [room.id]);

  // the page behind is inert and does not scroll while the panel is open; closing restores exactly that
  useLayoutEffect(() => {
    const layer = panel.current?.parentElement;
    const marked = [...document.body.children].filter((el) => el !== layer && !el.hasAttribute("inert"));
    for (const el of marked) el.setAttribute("inert", "");
    const html = document.documentElement;
    const overflow = html.style.overflow;
    html.style.overflow = "hidden";
    return () => {
      for (const el of marked) el.removeAttribute("inert");
      html.style.overflow = overflow;
      // the card of the last open room takes the focus back; when the room is gone, the screen title does
      // (after the commit, so that a card removed in the same commit is already gone)
      queueMicrotask(() => {
        const target = document.querySelector<HTMLElement>(`.room[data-room="${lastId.current}"]`)
          ?? document.querySelector<HTMLElement>(".office-title");
        target?.focus();
      });
    };
  }, []);

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.preventDefault(); close.current(); return; }
      if (e.key !== "Tab" || !panel.current) return;
      const list = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
      const first = list[0], last = list[list.length - 1];
      const active = document.activeElement;
      const inside = !!active && panel.current.contains(active);
      if (e.shiftKey && (!inside || active === first || active === heading.current)) {
        e.preventDefault(); last?.focus();
      } else if (!e.shiftKey && (!inside || active === last)) {
        e.preventDefault(); first?.focus();
      }
    };
    document.addEventListener("keydown", on);
    return () => document.removeEventListener("keydown", on);
  }, []);

  const open = ROOM_OPEN[room.id];
  const items = room.details.map(detailText);
  return createPortal(
    <div className="room-panel-layer">
      <div className="room-panel-scrim" data-testid="room-panel-scrim" onClick={() => onClose()} />
      <div ref={panel} className="room-panel" role="dialog" aria-modal="true" aria-labelledby="room-panel-h"
        data-room={room.id}>
        <header className="room-panel-head">
          <h2 id="room-panel-h" ref={heading} className="room-tag" tabIndex={-1}>{room.name}</h2>
          <span className="muted">Cập nhật lúc {stamp(data.now)}</span>
          <button type="button" className="icon-btn room-panel-close" aria-label="Đóng" onClick={() => onClose()}>✕</button>
        </header>
        <div className="room-panel-body">
          {stale && (
            <div className="banner" role="status">
              Số liệu có thể đã cũ — lần tải được cuối lúc {clock(data.now) ?? "—"}.
            </div>
          )}
          <dl className="metrics">
            {room.metrics.map((m) => {
              const f = figure(room.id, m);
              return [<dt key={`t-${m.label}`}>{m.label}</dt>, <dd key={`d-${m.label}`} className={f.cls}>{f.text}</dd>];
            })}
          </dl>
          {room.id === "debate" && <LeanBar metrics={room.metrics} />}
          {room.note != null && <p className="room-note">{room.note}</p>}
          {items.length > 0
            ? (
              <>
                <h3 className="label" id="room-panel-items">Mục ({items.length})</h3>
                <ul className="room-items" aria-labelledby="room-panel-items">
                  {items.map((it, i) => (
                    <li key={`${i}-${room.details[i].href}`}>
                      <a className={`room-item${it.lvl ? ` ${it.lvl}` : ""}`} href={room.details[i].href}>
                        <span className="room-item-kind">{it.kind}</span>
                        <span className={`room-item-main${it.cls ? ` ${it.cls}` : ""}`}>{it.main}</span>
                        {it.value != null && (
                          <span className={`room-item-value${it.valueCls ? ` ${it.valueCls}` : ""}`}>{it.value}</span>
                        )}
                        <span className="room-item-go" aria-hidden="true">›</span>
                      </a>
                    </li>
                  ))}
                </ul>
              </>
            )
            : <p className="muted room-items-empty">Chưa có mục nào</p>}
        </div>
        <footer className="room-panel-foot">
          <a className="room-panel-open" href={open.href}>Mở {open.screen}</a>
        </footer>
      </div>
    </div>,
    document.body,
  );
}
