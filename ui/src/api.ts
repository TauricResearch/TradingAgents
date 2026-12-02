import { useEffect, useState } from "react";

export type PriceKind = "live" | "last" | "close";
export type Index = {
  date?: string; last: number; prev: number | null; change: number | null; kind: PriceKind; as_of: string;
  prev_as_of?: string | null;
};
export type Alert = { at: string; level: "action" | "watch" | "info"; symbol: string; kind: string; message: string };
export type Tile = {
  symbol: string; held: boolean; price: number | null; ref: number | null; points: [string, number][];
  kind: PriceKind; as_of?: string | null; stop: number | null; zone: [number, number] | null; cost: number | null;
  weight: number | null; alert: boolean;
  action: string | null; buy_on: number | null; entry_zone: [number, number] | null;
};
export type ScanStatus = {
  running: boolean; in_session?: boolean; last_ok?: string | null; last_try?: string | null;
  next_at?: string | null; error?: string | null; failures?: number; red?: boolean; stale?: boolean;
  no_session?: boolean; book_error?: string | null;
};
export type Tcbs = { signed_in: boolean; expires_at: string | null; seconds_left: number | null; expired: boolean };
export type AccountSummary = {
  source: "live" | "last" | "close" | null; as_of: string | null; ref_as_of?: string | null;
  capital?: number | null; stocks?: number | null; cash?: number | null;
  unrealized?: number | null; unrealized_pct?: number | null; day?: number | null; if_sold?: number | null;
  sell_costs?: number | null; complete?: boolean | null; book_error?: string | null; message?: string;
};
export type WorldRow = { symbol: string; name: string; kind: "index" | "price" | "yield"; close: number; change: number | null;
  change_5?: number | null; change_20?: number | null; date: string };
export type Overview = {
  day: string; now: string; indices: Record<string, Index>;
  breadth: { above_ma50?: number | null; above_ma200?: number | null; up_20d?: number | null;
    foreign_net?: number | null; listings?: number; median_rsi?: number | null } | null;
  width: { up?: number; down?: number; foreign_net?: number | null; listings?: number } | null;
  world: WorldRow[];
  plan: { ranked_on: string | null; stance: string | null; exposure_pct: number | null; target_pct: number | null;
    triggers: Record<string, string | null> } | null;
  rerank: string[]; alerts: Alert[]; account: AccountSummary; tiles: Tile[]; scan: ScanStatus; tcbs: Tcbs;
};
export type AccountRow = {
  symbol: string; shares: number; available: number | null; settling: number | null; cost: number | null;
  price: number | null; ref: number | null; value: number | null; day: number | null;
  unrealized: number | null; unrealized_pct: number | null; weight: number | null; stop: number | null;
  at_stop: number | null; zone: [number, number] | null; change?: number | null;
};
export type Account = AccountSummary & { rows: AccountRow[]; fee_pct?: number; tax_pct?: number; change?: number | null };
export type Status = {
  scan: ScanStatus; tcbs: Tcbs; docgraph: { configured: boolean; url: string | null };
  collect: { day: string; at: string } | null;
};
export type Candle = { t: string; o: number; h: number; l: number; c: number; v: number };
export type TradeMarker = { day: string; time: string; side: string; price: number; shares: number; odd?: boolean };
export type Level = { entry_zone: [number, number] | null; stop: number | null; take_profit: number | null; cost: number | null };
export type ChartData = {
  symbol: string; tf: string;
  candles: Candle[];
  today: { candle: Candle | null; points: [string, number][]; source: "scan" | "bars" } | null;
  levels: Level;
  real_trades: TradeMarker[];
  paper_trades: TradeMarker[];
  alerts: Alert[];
  held: boolean; as_of: string; kind: PriceKind;
};

export async function getJSON<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json() as Promise<T>;
}

export type RoomId =
  "market" | "strategy" | "analysts" | "trading" | "risk" | "account" | "news" | "debate";
export type RoomMetric = { label: string; value: number | string | boolean | null };
type Zone = [number, number] | null;
export interface IndexDetail { kind: "index"; code: "VNINDEX" | "VN30"; last: number | null; change: number | null; as_of: string | null; href: string }
export interface WidthDetail { kind: "width"; up: number | null; down: number | null; listings: number | null; href: string }
export interface BreadthDetail { kind: "breadth"; above_ma50: number | null; above_ma200: number | null; up_20d: number | null; href: string }
export interface ForeignDetail { kind: "foreign"; net: number | null; source: "live" | "close" | null; href: string }
export interface StanceDetail { kind: "stance"; stance: string | null; exposure_pct: number | null; target_pct: number | null; ranked_on: string | null; href: string }
export interface PickDetail {
  kind: "pick"; symbol: string; held: boolean; action: string | null; buy_on: number | null; entry_zone: Zone;
  stop: number | null; href: string;
}
export interface RerankDetail { kind: "rerank"; text: string; href: string }
export interface ReportDetail {
  kind: "report"; name: string; type: string | null; ticker: string | null; basket: string | null; at: string | null; href: string;
}
export interface PositionDetail {
  kind: "position"; symbol: string; held: boolean; shares: number | null; price: number | null; action: string | null;
  buy_on: number | null; entry_zone: Zone; buy_today: boolean; href: string;
}
export interface KillDetail { kind: "kill"; on: boolean; href: string }
export interface AlertDetail {
  kind: "alert"; level: "action" | "watch"; symbol: string | null; alert_kind: string | null; message: string | null;
  at: string | null; href: string;
}
export interface TotalsDetail {
  kind: "totals"; capital: number | null; cash: number | null; stocks: number | null; unrealized: number | null;
  day: number | null; source: string | null; as_of: string | null; href: string;
}
export interface HoldingDetail {
  kind: "holding"; symbol: string; shares: number | null; cost: number | null; price: number | null; value: number | null;
  weight: number | null; unrealized_pct: number | null; href: string;
}
export interface AnalysisDetail {
  kind: "analysis"; ticker: string; symbol: string; at: string | null; report: string;
  news?: boolean; sentiment?: boolean; bull?: boolean; bear?: boolean; rating: string | null; href: string;
}
export type RoomDetail =
  | IndexDetail | WidthDetail | BreadthDetail | ForeignDetail | StanceDetail | PickDetail | RerankDetail
  | ReportDetail | PositionDetail | KillDetail | AlertDetail | TotalsDetail | HoldingDetail | AnalysisDetail;
export type Room = {
  id: RoomId; name: string; href: string; metrics: RoomMetric[]; note: string | null; details: RoomDetail[];
};
export type AgentId = "scan" | "morning" | "evening" | "collect" | "research" | "tcbs" | "docgraph";
export type AgentState = "ready" | "running" | "blocked" | "off";
export type OfficeAgent = { id: AgentId; name: string; state: AgentState; detail: string | null };
export type Tower = {
  agents_running: number; agents_total: number; attention: number; alerts: number; reports_today: number;
  run: RunStatus | null;
};
export type Attention = { level: "bad" | "warn"; text: string; href: string; title: string };
export type Activity = { at: string; text: string; href: string | null; title?: string | null };
export type Llm = { provider: string | null; deep: string | null; quick: string | null };
export type BoardRow = {
  symbol: string; shares: number | null; price: number | null; ref: number | null; change: number | null;
  change_pct: number | null; cost: number | null; unrealized_pct: number | null; alert: boolean;
};
export type Board = { as_of: string | null; kind: PriceKind | null; rows: BoardRow[] };
/** `GET /api/office`: what the "Văn phòng AI" screen and the top bar show. */
export type OfficeData = {
  now: string; day: string; tower: Tower; rooms: Room[]; agents: OfficeAgent[]; attention: Attention[];
  activity: Activity[]; llm: Llm; host: string; board: Board;
};

export function fetchOffice(): Promise<OfficeData> {
  return getJSON("/api/office");
}

export function getChart(symbol: string, tf = "day"): Promise<ChartData> {
  return getJSON(`/api/chart/${symbol}?tf=${tf}`);
}

export type ReplaySnapshot = {
  status: "idle" | "starting" | "running" | "paused" | "done";
  speed: number;
  day_index: number;
  days: string[];
  current_day: string;
  equity_curve: { day: string; equity: number; cash: number; vn30_benchmark: number }[];
  positions: { symbol: string; shares: number; cost: number; price: number }[];
  trades: { day: string; symbol: string; side: string; shares: number; price: number; time: string | null }[];
  alerts: Alert[];
  decisions: { symbol: string; side: string; shares: number; status: string; reasons: string[] }[];
  stats: { capital: number; equity: number; return_pct: number; vn30_pct: number; alpha: number; max_drawdown: number };
  error?: string;
};

export async function replayAction(action: string, body?: object): Promise<ReplaySnapshot> {
  const response = await fetch(`/api/replay/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) throw new Error(`replay/${action}: ${response.status}`);
  return response.json() as Promise<ReplaySnapshot>;
}

export function getReplay(): Promise<ReplaySnapshot> {
  return getJSON("/api/replay");
}

export type RunStatus = {
  status: "idle" | "started" | "running" | "done" | "error";
  command: string | null;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  report: string | null;
};

export function getRun(): Promise<RunStatus> {
  return getJSON("/api/run");
}

export function postRun(command: string): Promise<RunStatus> {
  return fetch(`/api/run/${command}`, { method: "POST" }).then((r) => {
    if (!r.ok) throw new Error(`run/${command}: ${r.status}`);
    return r.json() as Promise<RunStatus>;
  });
}

export type RunLog = { lines: string[]; total: number };

export function getRunLog(since = 0): Promise<RunLog> {
  return getJSON(`/api/run/log?since=${since}`);
}

export function postResearch(ticker: string): Promise<RunStatus> {
  return fetch("/api/run/research", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ticker }),
  }).then((r) => {
    if (!r.ok) throw new Error(`research: ${r.status}`);
    return r.json() as Promise<RunStatus>;
  });
}

export type Report = {
  filename: string;
  name: string;
  type: string;
  date: string;
  ticker: string | null;
  basket: string | null;
  is_dir: boolean;
};

export type TreeNode = {
  type: "file" | "dir";
  name: string;
  path: string;
  children?: TreeNode[];
};

export function getReports(): Promise<Report[]> {
  return getJSON("/api/reports");
}

export function getReportContent(filename: string): Promise<{ content: string }> {
  return getJSON(`/api/reports/${encodeURIComponent(filename)}`);
}

export function getReportTree(name: string): Promise<TreeNode[]> {
  return getJSON(`/api/reports/${encodeURIComponent(name)}/tree`);
}

export function getReportFile(name: string, path: string): Promise<{ content: string }> {
  return getJSON(`/api/reports/${encodeURIComponent(name)}/${path}`);
}

export function getReportFull(name: string): Promise<{ content: string }> {
  return getJSON(`/api/reports/${encodeURIComponent(name)}/full`);
}

export function postLogin(otp: string): Promise<{ ok: boolean; expires_at: string | null }> {
  return fetch("/api/login/tcbs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ otp }),
  }).then((r) => {
    if (!r.ok) return r.json().then((b: { detail?: string }) => { throw new Error(b.detail || `login: ${r.status}`); });
    return r.json();
  });
}

export function getLoginReady(): Promise<{ has_api_key: boolean }> {
  return getJSON("/api/login/tcbs/ready");
}

/** The overview: a GET on every (re)connect, then whatever the server pushes; the newest answer wins. */
export function useOverview() {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true, seq = 0, events: EventSource | null = null, retry: number | undefined;
    const load = () => {
      const mine = ++seq;
      getJSON<Overview>("/api/overview")
        .then((o) => { if (alive && mine === seq) { setData(o); setError(null); } })
        .catch((e: Error) => { if (alive && mine === seq) setError(e.message); });
    };
    const connect = () => {
      events = new EventSource("/api/events");
      events.onopen = load;
      events.addEventListener("overview", (e) => {
        if (!alive) return;
        try {
          const o = JSON.parse((e as MessageEvent).data);
          seq++;
          setData(o);
          setError(null);
        } catch {
          console.warn("bad overview event");
        }
      });
      events.onerror = () => {
        if (!alive) return;
        setError("Mất kết nối, đang kết nối lại…");
        if (events?.readyState === EventSource.CLOSED) {
          events.close();
          retry = window.setTimeout(connect, 5000);
        }
      };
    };
    load();
    connect();
    return () => {
      alive = false;
      clearTimeout(retry);
      events?.close();
    };
  }, []);
  return { data, error };
}
