import type { Summary } from "../lab/stats.ts";

export const fmtR = (r: number | null) => (r === null ? "n/a" : `${r >= 0 ? "+" : ""}${r.toFixed(2)}R`);
export const fmtPct = (x: number | null) => (x === null ? "n/a" : `${(x * 100).toFixed(1)}%`);
export const fmtMoney = (x: number) =>
  `${x < 0 ? "-" : ""}$${Math.abs(x).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export function printSummary(title: string, s: Summary): void {
  const pf =
    s.profitFactor === null ? "n/a" : Number.isFinite(s.profitFactor) ? s.profitFactor.toFixed(2) : "∞";
  console.log(title);
  console.log(
    `  ideas ${s.ideas}, filled ${s.filled} (not filled ${s.noFill}, expired ${s.expired})\n` +
      `  both targets ${s.target2}, first target ${s.target1}, stopped ${s.stops}, out at the close ${s.closes}\n` +
      `  win rate ${fmtPct(s.winRate)}, average ${fmtR(s.avgR)} a trade, total ${s.totalR.toFixed(1)}R, ` +
      `profit factor ${pf}\n` +
      `  worst run ${s.maxDrawdownR.toFixed(1)}R; paper P&L ${fmtMoney(s.pnl)}, max drawdown ${fmtMoney(-s.maxDrawdownPnl)}`,
  );
}

export function table(head: string[], rows: string[][], leftColumns = 1, alsoLeft: number[] = []): void {
  const widths = head.map((h, i) => Math.max(h.length, ...rows.map((r) => (r[i] ?? "").length)));
  const line = (cells: string[]) =>
    cells
      .map((c, i) =>
        i < leftColumns || alsoLeft.includes(i) ? c.padEnd(widths[i] ?? 0) : c.padStart(widths[i] ?? 0),
      )
      .join("  ")
      .trimEnd();
  console.log(line(head));
  console.log(widths.map((w) => "-".repeat(w)).join("  "));
  for (const r of rows) console.log(line(r));
}
