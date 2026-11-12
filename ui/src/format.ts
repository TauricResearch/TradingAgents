const MINUS = "−";
const whole = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 });
const two = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

type Num = number | null | undefined;

const r0 = (v: number) => Math.round(v) || 0;
const sign = (v: number) => (v > 0 ? "+" : v < 0 ? MINUS : "");

export const vnd = (v: Num) => (v == null ? "—" : sign(r0(v)) === MINUS ? MINUS + whole.format(-r0(v)) : whole.format(r0(v)));

export const signed = (v: Num) => (v == null ? "—" : sign(r0(v)) + whole.format(Math.abs(r0(v))));

const formats = new Map<number, Intl.NumberFormat>();
const fmt = (digits: number) => {
  let f = formats.get(digits);
  if (!f) formats.set(digits, (f = new Intl.NumberFormat("vi-VN", { minimumFractionDigits: digits, maximumFractionDigits: digits })));
  return f;
};

export const pct = (v: Num, digits = 2) => {
  if (v == null) return "—";
  const scaled = Math.round(v * 100 * 10 ** digits) / 10 ** digits || 0;
  return sign(scaled) + fmt(digits).format(Math.abs(scaled)) + "%";
};

export const idx = (v: Num) => (v == null ? "—" : two.format(v));

/** "flat" when the value is missing or within ``eps`` of zero (pass 0.00005 for a percent shown to 2 digits). */
export const tone = (v: Num, eps = 0) => (v == null || Math.abs(v) <= eps ? "flat" : v > 0 ? "up" : "down");

/** Colour of a percentage shown to 2 digits. */
export const pctTone = (v: Num) => tone(v, 0.00005);

export const priceLabel = (kind: string | null | undefined) =>
  kind === "live" ? "giá đang khớp"
    : kind === "last" ? "giá quét cuối phiên"
    : kind === "close" ? "giá đóng cửa"
    : "";

type WorldField = "change" | "change_5" | "change_20";
export const worldChange = (
  row: { kind: string; change?: Num; change_5?: Num; change_20?: Num },
  field: WorldField = "change",
) => {
  const v = row[field];
  return row.kind === "yield" ? (v == null ? "—" : sign(r0(v)) + Math.abs(r0(v)) + " bp") : pct(v);
};

/** A share of a whole (a weight, a breadth reading): a percent with no sign. */
export const share = (v: Num, digits = 1) => (v == null ? "—" : pct(Math.abs(v), digits).replace(/^\+/, ""));

/** "2026-11-09T13:44+07:00" → "13:44 ngày 09/11"; "2026-11-06" → "06/11"; read from the string, so it stays Hanoi time. */
export const stamp = (iso: string | null | undefined) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(iso ?? "");
  if (!m) return iso ?? "—";
  return m[4] ? `${m[4]}:${m[5]} ngày ${m[3]}/${m[2]}` : `${m[3]}/${m[2]}`;
};
