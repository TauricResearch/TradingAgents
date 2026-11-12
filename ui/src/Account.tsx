import { useCallback, useEffect, useRef, useState } from "react";
import type { Account as Data } from "./api";
import { pct, pctTone, priceLabel, share, signed, stamp, tone, vnd } from "./format";

export type Moves = { all: number; pct: Record<string, number> };

const ZERO: Moves = { all: 0, pct: {} };

/** A row's own move wins, even at 0, over the all-portfolio move. */
export const query = (m: Moves) => {
  const p = new URLSearchParams();
  if (m.all) p.set("all", String(m.all));
  for (const [s, v] of Object.entries(m.pct)) if (v || m.all) p.set(`pct.${s}`, String(v));
  return p.toString();
};

type ViewProps = {
  data: Data; onMove: (m: Moves) => void; moves?: Moves; onReset?: () => void;
  notice?: string | null; hypothetical?: boolean;
};

export function AccountView({ data, onMove, moves = ZERO, onReset, notice, hypothetical = false }: ViewProps) {
  if (data.source == null) return <div className="panel">{data.message}</div>;
  const hyp = hypothetical ? " (giả định)" : "";
  return (
    <>
      {hypothetical && <div className="banner bad" role="alert">GIẢ ĐỊNH: số dưới đây là nếu giá thay đổi như các thanh trượt, không phải tài khoản thật. Bấm "Đặt lại" để xem số thật.</div>}
      {notice && <div className="banner" role="alert">{notice}</div>}
      {data.book_error && <div className="banner" role="status">Không đọc được tài khoản ({data.book_error}): đang hiện số lúc {stamp(data.as_of)}. Đăng nhập lại: <code>tradingagents login tcbs</code></div>}
      <div className="row">
        <div className="panel"><div className="label">Tổng tài sản{hyp}{!hypothetical && ` · ${priceLabel(data.source)} · ${stamp(data.as_of)}`}</div><div className="big">{vnd(data.capital)}</div></div>
        <div className="panel"><div className="label">Lãi/lỗ chưa chốt{hyp}</div><div className={"big " + tone(data.unrealized)}>{signed(data.unrealized)}</div><div className={"muted " + pctTone(data.unrealized_pct)}>{pct(data.unrealized_pct)}</div></div>
        <div className="panel"><div className="label">Hôm nay</div>
          {hypothetical ? <div className="big flat">—</div> : <><div className={"big " + tone(data.day)}>{signed(data.day)}</div>{data.ref_as_of && <div className="muted">so với {data.ref_as_of}</div>}</>}
        </div>
        <div className="panel"><div className="label">Nếu bán hết bây giờ{hyp}</div><div className={"big " + tone(data.if_sold)}>{signed(data.if_sold)}</div><div className="muted">phí {(data.fee_pct ?? 0).toLocaleString("vi-VN")}% mỗi chiều, thuế {(data.tax_pct ?? 0).toLocaleString("vi-VN")}%</div></div>
        {hypothetical && <div className="panel"><div className="label">Chênh so với hiện tại</div><div className={"big " + tone(data.change)}>{signed(data.change)}</div></div>}
      </div>
      <div className="panel">
        <div className="label">Giả sử giá thay đổi · cả danh mục</div>
        <input type="range" min={-10} max={10} step={1} value={moves.all} aria-label="Cả danh mục" aria-valuetext={`${moves.all}%`}
          onChange={(e) => onMove({ ...moves, all: Number(e.target.value) })} /> <span>{moves.all}%</span>
        {onReset && <>
          <button type="button" onClick={onReset} style={{ marginLeft: 8 }}>Đặt lại</button>
          <button type="button" onClick={onReset} title="Tải số thật mới (đặt lại giả định)" style={{ marginLeft: 8 }}>Tải lại</button>
        </>}
      </div>
      <div className="panel tablewrap" style={{ marginTop: 8 }}>
        <table>
          <caption className="sr-only">Danh mục đang nắm giữ</caption>
          <thead><tr>
            {["Mã", "SL (bán được)", "Giá vốn", "Giá" + hyp, "Hôm nay", "Lãi/lỗ" + hyp, "%", "Tỷ trọng", "Cắt lỗ", "Nếu chạm cắt lỗ"].map((h, i) => <th key={h} scope="col" className={i === 0 ? "sticky" : undefined}>{h}</th>)}
            <th scope="col" style={{ textAlign: "left" }}>Giả sử</th>{hypothetical && <th scope="col">Chênh</th>}
          </tr></thead>
          <tbody>
            {data.rows.map((r) => {
              const v = moves.pct[r.symbol] ?? moves.all;
              return (
                <tr key={r.symbol}>
                  <th scope="row" className="sticky"><strong>{r.symbol}</strong></th>
                  <td className="num">{vnd(r.shares)}{r.available != null && ` (${vnd(r.available)})`}</td>
                  <td className="num">{vnd(r.cost)}</td>
                  <td className="num">{vnd(r.price)}</td>
                  <td className={"num " + (hypothetical ? "flat" : tone(r.day))}>{hypothetical ? "—" : signed(r.day)}</td>
                  <td className={"num " + tone(r.unrealized)}>{signed(r.unrealized)}</td>
                  <td className={"num " + pctTone(r.unrealized_pct)}>{pct(r.unrealized_pct)}</td>
                  <td className="num">{share(r.weight)}</td>
                  <td className="num">{vnd(r.stop)}</td>
                  <td className={"num " + tone(r.at_stop)}>{signed(r.at_stop)}</td>
                  <td><input type="range" min={-10} max={10} step={1} value={v} aria-label={`Giả sử ${r.symbol}`} aria-valuetext={`${v}%`}
                    onChange={(e) => onMove({ ...moves, pct: { ...moves.pct, [r.symbol]: Number(e.target.value) } })} /> <span>{v}%</span></td>
                  {hypothetical && <td className={"num " + tone(r.change)}>{signed(r.change)}</td>}
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="muted">"Bán được" là phần đã về tài khoản. Lãi lỗ chưa trừ lãi vay margin; giá vốn là số TCBS báo. Mã đã bán hết trong ngày không có trong bảng.</p>
      </div>
    </>
  );
}

const REFRESH_MS = 120_000;

export default function Account() {
  const [data, setData] = useState<Data | null>(null);
  const [shown, setShown] = useState<Moves>(ZERO);
  const [error, setError] = useState<string | null>(null);
  const [moves, setMoves] = useState<Moves>(ZERO);
  const movesRef = useRef<Moves>(ZERO);
  const timer = useRef<number | undefined>(undefined);
  const seq = useRef(0);
  const alive = useRef(true);
  const load = useCallback((m: Moves) => {
    const mine = ++seq.current;
    const q = query(m);
    const path = q ? `/api/account/whatif?${q}` : "/api/account";
    const prefix = q ? "Không tính được giả định: " : "Không đọc được tài khoản: ";
    (async () => {
      const response = await fetch(path);
      if (!response.ok) {
        let detail = `${path}: ${response.status}`;
        try {
          const body = await response.json();
          if (typeof body?.detail === "string") detail = body.detail;
        } catch { /* keep the status line */ }
        throw new Error(detail);
      }
      return (await response.json()) as Data;
    })().then((d) => { if (alive.current && mine === seq.current) { setData(d); setShown(m); setError(null); } })
      .catch((e: Error) => { if (alive.current && mine === seq.current) setError(prefix + e.message); });
  }, []);
  useEffect(() => {
    alive.current = true;
    load(ZERO);
    const every = window.setInterval(() => {
      if (document.visibilityState === "visible" && query(movesRef.current) === "" && timer.current === undefined) load(ZERO);
    }, REFRESH_MS);
    return () => { alive.current = false; window.clearTimeout(timer.current); window.clearInterval(every); };
  }, [load]);
  const onMove = (m: Moves) => {
    movesRef.current = m;
    setMoves(m);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { timer.current = undefined; load(m); }, 200);
  };
  const onReset = () => {
    window.clearTimeout(timer.current);
    timer.current = undefined;
    movesRef.current = ZERO;
    setMoves(ZERO);
    load(ZERO);
  };
  if (!data) {
    return error
      ? <div><p role="alert">{error}</p><button type="button" onClick={onReset}>Thử lại</button></div>
      : <p>Đang tải…</p>;
  }
  return <AccountView data={data} onMove={onMove} moves={moves} onReset={onReset} notice={error} hypothetical={query(shown) !== ""} />;
}
