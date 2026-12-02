import { useEffect, useState, type ReactNode } from "react";
import { useOverview, getJSON, type Overview as Data, type Tile, type AccountRow, type Account } from "./api";
import { highlight, useHashParams, DASHBOARD_SECTIONS } from "./hashParams";
import { idx, pct, pctTone, priceLabel, share, signed, tone, vnd, worldChange } from "./format";

function Banners({ data }: { data: Data }) {
  const { scan, tcbs } = data;
  const out: ReactNode[] = [];
  if (scan.red) out.push(<div key="red" className="banner bad" role="alert">Quét lỗi {scan.failures} lần liên tiếp: {scan.error}</div>);
  if (scan.stale) out.push(<div key="stale" className="banner" role="status">Số liệu cũ: lần quét thành công cuối lúc {scan.last_ok ?? "—"}.</div>);
  if (scan.book_error) out.push(<div key="book" className="banner" role="status">Không đọc được tài khoản ({scan.book_error}). <a href="#/control">Đăng nhập lại</a></div>);
  if (tcbs.expired) out.push(<div key="expired" className="banner bad" role="alert">Phiên TCBS đã hết hạn. <a href="#/control">Đăng nhập lại</a></div>);
  else if (tcbs.signed_in && tcbs.seconds_left != null && tcbs.seconds_left < 3600) {
    out.push(<div key="tcbs" className="banner" role="status">Đăng nhập TCBS còn {Math.floor(tcbs.seconds_left / 60)} phút.</div>);
  }
  if (scan.no_session) out.push(<div key="holiday" className="banner" role="status">Hôm nay không có phiên.</div>);
  return <>{out}</>;
}

function targetLabel(t: Tile): string {
  const parts: string[] = [];
  if (t.action === "trim") parts.push("Trim");
  else if (t.action === "buy") parts.push(`Mua đợt ${t.buy_on ?? 0}`);
  else if (t.action === "add") parts.push(`Thêm đợt ${t.buy_on ?? 0}`);
  else if (t.held && t.action !== "trim") parts.push("Giữ");
  if (t.stop != null) parts.push(`cắt lỗ ${vnd(t.stop)}`);
  if (t.entry_zone) parts.push(`vùng mua ${vnd(t.entry_zone[0])}–${vnd(t.entry_zone[1])}`);
  return parts.join(" · ") || "—";
}

function HoldingsTable({ tiles, rows, day }: { tiles: Tile[]; rows: AccountRow[]; day: string }) {
  const rowMap = new Map(rows.map((r) => [r.symbol, r]));
  return (
    <table className="dashboard-table" data-section="holdings" aria-label="Danh mục">
      <thead>
        <tr>
          <th>Mã</th><th>Giá</th><th>Hôm nay</th><th>Lãi/lỗ</th><th>%</th><th>Tỷ trọng</th><th className="target-col">Mục tiêu hôm nay</th>
        </tr>
      </thead>
      <tbody>
        {tiles.map((t) => {
          const r = rowMap.get(t.symbol);
          const change = t.price != null && t.ref ? t.price / t.ref - 1 : null;
          return (
            <tr key={t.symbol} data-symbol={t.symbol} className={t.alert ? "alert" : ""} onClick={() => { window.location.hash = `#/chart/${t.symbol}`; }} style={{ cursor: "pointer" }}>
              <td><strong>{t.symbol}</strong>{!t.held && <span className="muted"> (KH)</span>}</td>
              <td>{vnd(t.price)}</td>
              <td className={pctTone(change)}>{pct(change)}</td>
              <td className={tone(r?.unrealized)}>{r ? signed(r.unrealized) : "—"}</td>
              <td className={pctTone(r?.unrealized_pct)}>{r ? pct(r.unrealized_pct) : "—"}</td>
              <td>{share(t.weight)}</td>
              <td className="target-col">{targetLabel(t)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function DashboardView({ overview, accountRows }: { overview: Data; accountRows: AccountRow[] }) {
  const a = overview.account;
  const p = overview.plan;
  return (
    <>
      <Banners data={overview} />

      <div className="dashboard-summary">
        {a.source == null ? <div className="panel">{a.message ?? "Chưa có dữ liệu tài khoản."}</div> : <>
          <div className="panel"><div className="label">Tổng tài sản · {priceLabel(a.source)}</div><div className="big">{vnd(a.capital)}</div><div className="muted">CP {vnd(a.stocks)} · tiền {vnd(a.cash)}</div></div>
          <div className="panel"><div className="label">Lãi/lỗ chưa chốt</div><div className={"big " + tone(a.unrealized)}>{signed(a.unrealized)}</div><div className="muted">{pct(a.unrealized_pct)}{a.complete === false && " · thiếu giá vài mã"}</div></div>
          <div className="panel"><div className="label">Lãi/lỗ hôm nay</div><div className={"big " + tone(a.day)}>{signed(a.day)}</div>{a.ref_as_of && <div className="muted">so với {a.ref_as_of}</div>}</div>
          <div className="panel"><div className="label">Kế hoạch</div>
            {p ? <>{p.stance ?? "—"} · {p.exposure_pct == null ? "—" : `${p.exposure_pct}%`} vốn</> : <span className="muted">Chưa có</span>}
            {overview.rerank.length > 0 && <div className="banner" role="status">Nên xếp hạng lại</div>}
          </div>
        </>}
      </div>

      <HoldingsTable tiles={overview.tiles} rows={accountRows} day={overview.day} />

      <div className="dashboard-bottom">
        <section className="dashboard-alerts" data-section="alerts" aria-label="Cảnh báo">
          <div className="label">Cảnh báo {overview.scan.last_ok ? `· quét lúc ${overview.scan.last_ok}` : ""}</div>
          {overview.alerts.length === 0 && <div className="muted">Chưa có cảnh báo hôm nay.</div>}
          {overview.alerts.map((al, i) => <div key={i} className={"alert " + al.level}>{al.at} {al.symbol}: {al.message}</div>)}
        </section>

        <section className="dashboard-market" data-section="market" aria-label="Thị trường">
          <div className="label">Thị trường</div>
          {Object.entries(overview.indices).map(([code, ix]) => (
            <div key={code}>{code} <strong>{idx(ix.last)}</strong> <span className={pctTone(ix.change)}>{pct(ix.change)}</span></div>
          ))}
          {(() => {
            const b = overview.breadth;
            const fn = overview.width?.foreign_net ?? b?.foreign_net;
            return (b || fn != null) ? (
              <div style={{ marginTop: 4 }}>
                {b && <div className="muted">Độ rộng: MA50 {share(b.above_ma50, 0)} · MA200 {share(b.above_ma200, 0)} · tăng 20 phiên {share(b.up_20d, 0)}</div>}
                {fn != null && <div className="muted">Khối ngoại {pct(fn, 1)} khối lượng</div>}
              </div>
            ) : null;
          })()}
          {overview.world.length > 0 && <div className="label" style={{ marginTop: 8 }}>Thế giới</div>}
          {overview.world.map((w) => <div key={w.symbol}>{w.name} <span className={pctTone(w.change)}>{worldChange(w)}</span></div>)}
        </section>
      </div>
    </>
  );
}

export default function Dashboard() {
  const { data, error } = useOverview();
  const [rows, setRows] = useState<AccountRow[]>([]);

  useEffect(() => {
    let alive = true;
    const load = () => getJSON<Account>("/api/account").then((a) => { if (alive) setRows(a.rows); }).catch(() => {});
    load();
    const id = setInterval(load, 120_000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const { params, query } = useHashParams();
  const ready = !!data;
  useEffect(() => {
    if (!ready) return;
    const symbol = (params.get("symbol") ?? "").toUpperCase();
    const section = params.get("section") ?? "";
    let el: HTMLElement | null = null;
    if (symbol) {
      el = Array.from(document.querySelectorAll<HTMLElement>("tr[data-symbol]"))
        .find((r) => r.dataset.symbol?.toUpperCase() === symbol) ?? null;
    }
    if (!el && (DASHBOARD_SECTIONS as readonly string[]).includes(section)) {
      el = document.querySelector<HTMLElement>(`[data-section="${section}"]`);
    }
    if (!el) return;
    return highlight(el);
    // keyed on the raw query: overview refreshes must not re-highlight
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, ready]);

  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <>{error && <div className="banner" role="status">{error}</div>}<DashboardView overview={data} accountRows={rows} /></>;
}
