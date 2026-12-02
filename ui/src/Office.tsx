import { useEffect, useRef, useState } from "react";
import { fetchOffice, type Activity, type AgentState, type Attention, type OfficeAgent, type OfficeData, type Room,
  type RoomMetric, type Tower } from "./api";
import { pct, pctTone, signed, stamp, tone, vnd } from "./format";
import { useHashParams } from "./hashParams";
import PriceBoard, { type Flashes } from "./PriceBoard";
import RoomPanel from "./RoomPanel";

const REFRESH_MS = 10_000;
const FLASH_MS = 1500;
const VIEW_KEY = "office-view";
const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";
/** The ticker only runs from this many entries on. */
const TICKER_MIN = 4;

export type View = "3d" | "flat";

const STATES: Record<AgentState, string> = {
  ready: "Sẵn sàng", running: "Đang chạy", blocked: "Bị chặn", off: "Tắt",
};

const readView = (): View => {
  try {
    return localStorage.getItem(VIEW_KEY) === "flat" ? "flat" : "3d";
  } catch {
    return "3d";
  }
};

const saveView = (view: View) => {
  try {
    localStorage.setItem(VIEW_KEY, view);
  } catch {
    // blocked storage: the choice lasts as long as the screen
  }
};

function AttentionBox({ items }: { items: Attention[] }) {
  return (
    <section className="attention panel" aria-labelledby="att-h">
      <div className="sec-head">
        <h2 id="att-h" className="room-tag">Cần chú ý{items.length > 0 && ` (${items.length})`}</h2>
      </div>
      {items.length === 0
        ? <p className="muted att-empty"><span className="ok" aria-hidden="true">✓</span> Không có gì cần chú ý</p>
        : (
          <ul className="att-list">
            {items.map((a, i) => (
              <li key={i}>
                <a className={`att att-${a.level}`} href={a.href} title={a.title || undefined}>
                  <span className="sym" aria-hidden="true">{a.level === "bad" ? "!" : "•"}</span>
                  <span>
                    <span className="sr-only">{a.level === "bad" ? "Nghiêm trọng: " : "Lưu ý: "}</span>
                    {a.text}
                  </span>
                </a>
              </li>
            ))}
          </ul>
        )}
    </section>
  );
}

function ControlTower({ tower }: { tower: Tower }) {
  const stats: [string, string | number, string?][] = [
    ["Agent đang chạy", `${tower.agents_running}/${tower.agents_total}`],
    ["Cần chú ý", tower.attention, tower.attention > 0 ? "down" : undefined],
    ["Cảnh báo hôm nay", tower.alerts],
    ["Báo cáo hôm nay", tower.reports_today],
  ];
  const { run } = tower;
  return (
    <section className="tower" aria-labelledby="tower-h">
      <div className="sec-head"><h2 id="tower-h" className="room-tag">Trung tâm điều hành AI</h2></div>
      <div className="tower-stats">
        {stats.map(([label, value, cls]) => (
          <div key={label} className="panel">
            <div className="label">{label}</div>
            <div className={cls ? `big ${cls}` : "big"}>{value}</div>
          </div>
        ))}
      </div>
      {run?.status === "running" && (
        <div className="tower-run">
          <span className="dot" aria-hidden="true" />
          <span>Đang chạy: {run.command} từ {stamp(run.started_at)}</span>
        </div>
      )}
    </section>
  );
}

function Agents({ agents, tower }: { agents: OfficeAgent[]; tower: Tower }) {
  return (
    <section className="agents panel" aria-labelledby="agents-h">
      <div className="sec-head">
        <h2 id="agents-h" className="room-tag">Agent</h2>
        <span className="muted">{tower.agents_running}/{tower.agents_total} đang chạy</span>
      </div>
      <ul className="agent-list">
        {agents.map((a) => (
          <li key={a.id} className={`agent state-${a.state}`} title={a.detail ?? undefined}>
            <span className="dot" aria-hidden="true" />
            <span className="name" title={a.detail ? undefined : a.name}>{a.name}</span>
            <span className="state">{STATES[a.state]}</span>
            {a.state === "blocked" && a.detail && <span className="why">{a.detail}</span>}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A room's figure as text and colour; the metrics carry no type, so the room and label say which it is. */
export function figure(room: Room["id"], { label, value }: RoomMetric): { text: string; cls?: string } {
  if (value == null) return { text: "—", cls: "flat" };
  if (typeof value === "boolean") return value ? { text: "Bật", cls: "down strong" } : { text: "Tắt", cls: "flat" };
  if (typeof value === "string") return { text: label === "Xếp hạng ngày" ? stamp(value) : value };
  if (room === "market") return { text: pct(value), cls: pctTone(value) };
  if (room === "strategy" && (label === "Tỷ trọng CP" || label === "Mục tiêu")) return { text: `${value}%` };
  if (room === "account") {
    return label === "Tổng tài sản" ? { text: vnd(value) } : { text: signed(value), cls: tone(value) };
  }
  if (value > 0 && (label === "Cảnh báo hành động" || label === "Nghiêng Bear")) return { text: String(value), cls: "down" };
  if (value > 0 && label === "Nghiêng Bull") return { text: String(value), cls: "up" };
  return { text: String(value) };
}

const LEANS = [["Nghiêng Bull", "b"], ["Trung lập", "n"], ["Nghiêng Bear", "r"], ["Chưa rõ", "u"]] as const;

export function LeanBar({ metrics }: { metrics: RoomMetric[] }) {
  const parts = LEANS.map(([label, cls]) => ({ cls, n: Number(metrics.find((m) => m.label === label)?.value) || 0 }));
  if (!parts.some((p) => p.n > 0)) return null;
  return (
    <div className="lean-bar" aria-hidden="true">
      {parts.map((p) => <span key={p.cls} className={p.cls} style={{ flexGrow: p.n }} />)}
    </div>
  );
}

function RoomCard({ room, open, onOpen }: { room: Room; open: boolean; onOpen: () => void }) {
  return (
    <a className={open ? "room room-open" : "room"} data-room={room.id} href={`#/office?room=${room.id}`} onClick={(e) => { if (e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) onOpen(); }}>
      <h3 className="room-tag">{room.name}</h3>
      <dl className="metrics">
        {room.metrics.map((m) => {
          const f = figure(room.id, m);
          return [<dt key={`t-${m.label}`}>{m.label}</dt>, <dd key={`d-${m.label}`} className={f.cls}>{f.text}</dd>];
        })}
      </dl>
      {room.id === "debate" && <LeanBar metrics={room.metrics} />}
      {room.note && <p className="room-note">{room.note}</p>}
      <div className="room-foot">
        {/* decoration of the floor plan: only the 3D view shows it */}
        <div className="desks" aria-hidden="true">
          {[0, 1, 2].map((i) => <span key={i} className="desk"><span className="desk-screen" /></span>)}
        </div>
        <span className="room-more">Xem chi tiết</span>
      </div>
    </a>
  );
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(() => window.matchMedia(REDUCED_MOTION).matches);
  useEffect(() => {
    const query = window.matchMedia(REDUCED_MOTION);
    const on = (e: MediaQueryListEvent) => setReduced(e.matches);
    query.addEventListener("change", on);
    return () => query.removeEventListener("change", on);
  }, []);
  return reduced;
}

export const clock = (at: string) => /\d{2}:\d{2}/.exec(at)?.[0];

function Entry({ item, copy }: { item: Activity; copy?: boolean }) {
  const time = clock(item.at);
  const body = <><span className="t">{time ?? "—"}</span> · {item.text}</>;
  const full = `${time ?? "—"} · ${item.text}${item.title ? ` — ${item.title}` : ""}`;
  return (
    <li className={copy ? "dup" : undefined} aria-hidden={copy || undefined}>
      {item.href
        ? <a href={item.href} title={full} tabIndex={copy ? -1 : undefined}>{body}</a>
        : <span title={full}>{body}</span>}
    </li>
  );
}

function Ticker({ items }: { items: Activity[] }) {
  const reduced = useReducedMotion();
  const [paused, setPaused] = useState(false);
  const runs = !reduced && items.length >= TICKER_MIN;
  return (
    <section className={`ticker${runs ? " running" : ""}${paused ? " paused" : ""}`} aria-labelledby="tick-h">
      <h2 id="tick-h" className="ticker-tag">Đang diễn ra</h2>
      <div className="ticker-view">
        {items.length === 0
          ? <span className="muted ticker-empty">Chưa có hoạt động hôm nay</span>
          : (
            <ul className="ticker-track"
              style={runs ? { animationDuration: `${Math.max(30, items.length * 6)}s` } : undefined}>
              {items.map((a, i) => <Entry key={i} item={a} />)}
              {runs && items.map((a, i) => <Entry key={`copy-${i}`} item={a} copy />)}
            </ul>
          )}
      </div>
      {runs && (
        <button type="button" className="icon-btn" aria-pressed={paused}
          aria-label={paused ? "Chạy dải tin" : "Tạm dừng dải tin"} onClick={() => setPaused((p) => !p)}>
          {paused ? "▶" : "⏸"}
        </button>
      )}
    </section>
  );
}

function ViewToggle({ view, onToggle }: { view: View; onToggle: () => void }) {
  const on = view === "3d";
  return (
    <button type="button" className="icon-btn view-toggle" aria-pressed={on} onClick={onToggle}
      aria-label={on ? "Chế độ xem: 3D. Bấm để chuyển sang Phẳng" : "Chế độ xem: Phẳng. Bấm để chuyển sang 3D"}>
      <span aria-hidden="true">{on ? "▦ " : "⊞ "}</span>{on ? "Phẳng" : "3D"}
    </button>
  );
}

type ViewProps = { data: OfficeData | null; error?: string | null; flashes?: Flashes };

export function OfficeView({ data, error = null, flashes }: ViewProps) {
  const [view, setView] = useState(readView);
  const toggle = () => {
    const next: View = view === "3d" ? "flat" : "3d";
    saveView(next);
    setView(next);
  };
  const { params } = useHashParams();
  const roomId = params.get("room");
  const open = (data && roomId && data.rooms.find((r) => r.id === roomId)) || null;
  // a panel opened by a card click leaves a history entry, which closing pops; one opened by URL replaces the hash
  const viaCard = useRef(false);
  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (open) shown.current = open.id;
    else {
      const gone = shown.current !== null && shown.current === roomId;
      shown.current = null;
      viaCard.current = false;
      if (gone) window.location.replace("#/office"); // the open room left the data
    }
  }, [open, roomId]);
  const close = () => {
    if (viaCard.current) history.back();
    else window.location.replace("#/office");
  };
  return (
    <>
      <div className="office-head">
        <h1 className="office-title" tabIndex={-1}>Văn phòng AI</h1>
        {data && <span className="muted">Cập nhật lúc {stamp(data.now)}</span>}
        {data && <ViewToggle view={view} onToggle={toggle} />}
      </div>
      {!data && !error && <p className="muted" role="status">Đang tải…</p>}
      {!data && error && (
        <div className="banner bad" role="alert">Không tải được văn phòng: {error}. Đang thử lại mỗi 10 giây.</div>
      )}
      {data && error && (
        <div className="banner" role="status">
          Số liệu có thể đã cũ — lần tải được cuối lúc {clock(data.now) ?? "—"}.
        </div>
      )}
      {data && (
        // One DOM for both views and every width: the class and the CSS alone decide where each part sits.
        <div className={`office office-${view}`}>
          <AttentionBox items={data.attention} />
          <ControlTower tower={data.tower} />
          <Agents agents={data.agents} tower={data.tower} />
          <div className="office-floor">
            <PriceBoard board={data.board} flashes={flashes} />
            <section className="rooms" aria-label="Các phòng">
              {data.rooms.map((r) => <RoomCard key={r.id} room={r} open={open?.id === r.id} onOpen={() => { viaCard.current = true; }} />)}
            </section>
          </div>
          <Ticker items={data.activity} />
        </div>
      )}
      {data && open && <RoomPanel room={open} data={data} stale={!!error} onClose={close} />}
    </>
  );
}

/** The rows whose price moved since the previous load. */
function priceMoves(before: OfficeData, after: OfficeData): Flashes {
  const old = new Map(before.board.rows.map((r) => [r.symbol, r.price]));
  const moves: Flashes = {};
  for (const { symbol, price } of after.board.rows) {
    const was = old.get(symbol);
    if (was != null && price != null && was !== price) moves[symbol] = price > was ? "flash-up" : "flash-down";
  }
  return moves;
}

export default function Office() {
  const [state, setState] = useState<{ data: OfficeData | null; error: string | null; flashes: Flashes }>(
    { data: null, error: null, flashes: {} });

  useEffect(() => {
    let alive = true, seq = 0, applied = 0;
    let last: OfficeData | null = null;
    let timer: number | undefined;
    const unflash = () => setState((s) => ({ ...s, flashes: {} }));
    const load = () => {
      const mine = ++seq;
      // an answer that arrives after a newer one is dropped
      const fresh = () => {
        if (!alive || mine < applied) return false;
        applied = mine;
        return true;
      };
      fetchOffice().then((data) => {
        if (!fresh()) return;
        const flashes = last ? priceMoves(last, data) : {};
        last = data;
        clearTimeout(timer);
        if (Object.keys(flashes).length) timer = window.setTimeout(unflash, FLASH_MS);
        setState({ data, error: null, flashes });
      }).catch((e: Error) => {
        if (!fresh()) return;
        clearTimeout(timer);
        setState((s) => ({ ...s, error: e.message, flashes: {} }));
      });
    };
    load();
    const id = setInterval(() => { if (document.visibilityState === "visible") load(); }, REFRESH_MS);
    return () => { alive = false; clearInterval(id); clearTimeout(timer); };
  }, []);

  return <OfficeView {...state} />;
}
