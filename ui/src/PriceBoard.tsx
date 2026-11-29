import type { Board, BoardRow, PriceKind } from "./api";
import { pct, signed, stamp, vnd } from "./format";

export type Flashes = Record<string, "flash-up" | "flash-down">;

const KINDS: Record<PriceKind, string> = { live: "Trực tiếp", last: "Phiên gần nhất", close: "Giá đóng cửa" };

/** The colour of a price board figure by its sign, as on an exchange board. */
const px = (v: number | null) => (v == null ? "px-none" : v > 0 ? "px-up" : v < 0 ? "px-down" : "px-ref");

const COLUMNS: [text: string, label?: string][] = [
  ["Mã"], ["Giá"], ["+/-", "Thay đổi"], ["%", "Thay đổi phần trăm"], ["KL", "Khối lượng nắm giữ"], ["Giá vốn"],
  ["Lãi/lỗ"],
];

function Row({ row, flash }: { row: BoardRow; flash?: string }) {
  const tone = px(row.change);
  return (
    <tr className={row.alert ? "board-alert" : undefined}>
      <th scope="row">
        <a href={`#/chart/${row.symbol}`}>
          {row.alert && (
            <>
              <span className="board-flag" aria-hidden="true">!</span>
              <span className="sr-only">Có cảnh báo: </span>
            </>
          )}
          {row.symbol}
        </a>
      </th>
      <td className={flash ? `${tone} ${flash}` : tone}>{vnd(row.price)}</td>
      <td className={tone}>{signed(row.change)}</td>
      <td className={tone}>{pct(row.change_pct)}</td>
      <td>{vnd(row.shares)}</td>
      <td>{vnd(row.cost)}</td>
      <td className={px(row.unrealized_pct)}>{pct(row.unrealized_pct)}</td>
    </tr>
  );
}

/** "Bảng giá danh mục": the listings held, drawn like an exchange's price board. */
export default function PriceBoard({ board, flashes = {} }: { board: Board; flashes?: Flashes }) {
  const kind = board.kind ? KINDS[board.kind] : undefined;
  return (
    <section className="board" aria-labelledby="board-h">
      <div className="board-head">
        <h2 id="board-h" className="board-title">Bảng giá danh mục</h2>
        <span className="board-sub" id="board-sub">{kind && board.as_of ? `${kind} · ${stamp(board.as_of)}` : "—"}</span>
        {board.rows.length > 0 && <span className="board-count">{board.rows.length} mã</span>}
      </div>
      <div className="board-scroll" tabIndex={0} aria-labelledby="board-h">
        <table className="board-table" aria-labelledby="board-h" aria-describedby="board-sub">
          <thead>
            <tr>{COLUMNS.map(([text, label]) => <th key={text} scope="col" aria-label={label}>{text}</th>)}</tr>
          </thead>
          <tbody>
            {board.rows.map((r) => <Row key={r.symbol} row={r} flash={flashes[r.symbol]} />)}
          </tbody>
        </table>
      </div>
      {board.rows.length === 0 && <p className="board-empty">Chưa nắm giữ mã nào</p>}
    </section>
  );
}
