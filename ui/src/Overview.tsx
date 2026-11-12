import type { ReactNode } from "react";
import { useOverview, type Overview as Data, type Tile } from "./api";
import { idx, pct, pctTone, priceLabel, share, signed, tone, vnd, worldChange } from "./format";
import ErrorBoundary from "./ErrorBoundary";
import Sparkline from "./Sparkline";

const STANCE: Record<string, string> = { defensive: "phòng thủ", neutral: "trung tính", aggressive: "tích cực" };

function Banners({ data }: { data: Data }) {
  const { scan, tcbs } = data;
  const out: ReactNode[] = [];
  if (scan.red) out.push(<div key="red" className="banner bad" role="alert">Quét lỗi {scan.failures} lần liên tiếp: {scan.error}</div>);
  if (scan.stale) out.push(<div key="stale" className="banner" role="status">Số liệu cũ: lần quét thành công cuối lúc {scan.last_ok ?? "—"}.</div>);
  if (scan.book_error) out.push(<div key="book" className="banner" role="status">Không đọc được tài khoản ({scan.book_error}). Đăng nhập lại: <code>tradingagents login tcbs</code></div>);
  if (tcbs.expired) out.push(<div key="expired" className="banner bad" role="alert">Phiên đăng nhập TCBS đã hết hạn: <code>tradingagents login tcbs</code></div>);
  else if (tcbs.signed_in && tcbs.seconds_left != null && tcbs.seconds_left < 3600) {
    out.push(<div key="tcbs" className="banner" role="status">Đăng nhập TCBS còn {Math.floor(tcbs.seconds_left / 60)} phút.</div>);
  }
  if (scan.no_session) out.push(<div key="holiday" className="banner" role="status">Hôm nay không có phiên: dừng quét đến ngày mai.</div>);
  return <>{out}</>;
}

function TileView({ day, t }: { day: string; t: Tile }) {
  const empty = <div className="muted" style={{ height: 48 }}>Chưa có giá trong ngày</div>;
  const change = t.price != null && t.ref ? t.price / t.ref - 1 : null;
  return (
    <div className={"panel tile" + (t.alert ? " alert" : "")}
         onClick={() => { window.location.hash = `#/chart/${t.symbol}`; }}
         style={{ cursor: "pointer" }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <strong>{t.symbol}{t.alert && " · cảnh báo"}</strong>
        <span className={pctTone(change)}>{vnd(t.price)} <span className="muted">{pct(change)}</span></span>
      </div>
      {t.points.length > 0
        ? <ErrorBoundary fallback={empty}><Sparkline day={day} points={t.points} stop={t.stop} zone={t.zone} /></ErrorBoundary>
        : empty}
      <div className="muted">
        {priceLabel(t.kind)}{t.as_of ? ` ${t.as_of}` : ""} · {t.held ? `Giá vốn ${vnd(t.cost)} · ${share(t.weight)} vốn` : "Trong kế hoạch"}
        {t.stop != null && ` · cắt lỗ ${vnd(t.stop)}`}
        {t.zone && ` · vùng mua ${vnd(t.zone[0])}–${vnd(t.zone[1])}`}
      </div>
    </div>
  );
}

export function OverviewView({ data }: { data: Data }) {
  const a = data.account;
  const b = data.breadth;
  return (
    <>
      <Banners data={data} />
      <div className="layout">
        <section>
          <div className="row">
            {Object.entries(data.indices).map(([code, i]) => (
              <div key={code} className="panel">
                <div className="label">{code} · {priceLabel(i.kind)}</div>
                <div className="big">{idx(i.last)} <span className={pctTone(i.change)}>{pct(i.change)}</span></div>
                {i.kind === "close" && <div className="muted">{i.prev_as_of ? `so với ${i.prev_as_of}` : i.as_of}</div>}
              </div>
            ))}
            <div className="panel">
              <div className="label">Độ rộng VN30</div>
              {b ? <>MA50 {share(b.above_ma50, 0)} · MA200 {share(b.above_ma200, 0)} · tăng 20 phiên {share(b.up_20d, 0)}</> : "—"}
              <div className="muted">Khối ngoại {pct(data.width?.foreign_net ?? b?.foreign_net, 1)} khối lượng</div>
            </div>
          </div>

          <div className="row">
            {a.source == null ? <div className="panel">{a.message}</div> : <>
              <div className="panel"><div className="label">Tổng tài sản · {priceLabel(a.source)}</div><div className="big">{vnd(a.capital)}</div><div className="muted">CP {vnd(a.stocks)} · tiền {vnd(a.cash)}</div></div>
              <div className="panel"><div className="label">Lãi/lỗ chưa chốt</div><div className={"big " + tone(a.unrealized)}>{signed(a.unrealized)}</div><div className="muted">{pct(a.unrealized_pct)}{a.complete === false && " · thiếu giá vài mã"}</div></div>
              <div className="panel"><div className="label">Lãi/lỗ hôm nay</div><div className={"big " + tone(a.day)}>{signed(a.day)}</div>{a.ref_as_of && <div className="muted">so với {a.ref_as_of}</div>}</div>
              <div className="panel"><div className="label">Nếu bán hết bây giờ</div><div className={"big " + tone(a.if_sold)}>{signed(a.if_sold)}</div><div className="muted">phí và thuế {vnd(a.sell_costs)}</div></div>
            </>}
          </div>

          <div className="label">Mã đang giữ và trong kế hoạch</div>
          <div className="tiles">{data.tiles.map((t) => <TileView key={t.symbol} day={data.day} t={t} />)}</div>

          <div className="row">
            <div className="panel">
              <div className="label">Kế hoạch</div>
              {data.plan
                ? <>Xếp hạng {data.plan.ranked_on ?? "—"} · {data.plan.stance ? (STANCE[data.plan.stance] ?? data.plan.stance) : "—"} · {data.plan.exposure_pct == null ? "—" : `${data.plan.exposure_pct}%`} vốn vào cổ phiếu
                    <div className="muted">{Object.entries(data.plan.triggers).map(([k, v]) => `${k === "cut" ? "cắt" : "đợt " + k}: ${v ?? "chưa"}`).join(" · ")}</div></>
                : <>Chưa có kế hoạch: chạy <code>tradingagents rank VN30 --portfolio tcbs</code></>}
              {data.rerank.length > 0 && <div className="banner" role="status">Nên xếp hạng lại: {data.rerank.join("; ")}</div>}
            </div>
            <div className="panel">
              <div className="label">Thế giới</div>
              {data.world.map((w) => <div key={w.symbol}>{w.name} <span className={w.kind === "yield" ? tone(w.change) : pctTone(w.change)}>{worldChange(w)}</span> <span className="muted">20 phiên {worldChange(w, "change_20")}</span></div>)}
            </div>
          </div>
        </section>

        <aside className="panel alerts" aria-label="Cảnh báo">
          <div className="label">Cảnh báo {data.scan.last_ok ? `· quét lúc ${data.scan.last_ok}` : ""}</div>
          {data.alerts.length === 0 && <div className="muted">Chưa có cảnh báo hôm nay.</div>}
          {data.alerts.map((al, i) => <div key={i} className={"alert " + al.level}>{al.at} {al.symbol}: {al.message}</div>)}
          {data.alerts.length > 0 && <a href="#/alerts" className="muted see-all">Xem tất cả →</a>}
          {data.scan.next_at && <div className="muted">Lần quét tới: {data.scan.next_at}</div>}
        </aside>
      </div>
    </>
  );
}

export default function Overview() {
  const { data, error } = useOverview();
  if (!data) return <p>{error ? `Không đọc được dữ liệu: ${error}` : "Đang tải…"}</p>;
  return <>{error && <div className="banner" role="status">{error}</div>}<OverviewView data={data} /></>;
}
