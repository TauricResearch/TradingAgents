import { idx, pct, pctTone, priceLabel, signed, tone, vnd, worldChange } from "./format";
import { share, stamp } from "./format";

test("money is written the Vietnamese way", () => {
  expect(vnd(11065919)).toBe("11.065.919");
  expect(vnd(null)).toBe("—");
  expect(signed(-532809)).toBe("−532.809");
  expect(signed(7390)).toBe("+7.390");
  expect(signed(0)).toBe("0");
});

test("percentages and index levels", () => {
  expect(pct(-0.0476)).toBe("−4,76%");
  expect(pct(0.0205, 1)).toBe("+2,1%");
  expect(pct(undefined)).toBe("—");
  expect(idx(1725.36)).toBe("1.725,36");
});

test("tone, price kind, and a yield's change in basis points", () => {
  expect(tone(-1)).toBe("down");
  expect(tone(2)).toBe("up");
  expect(tone(0)).toBe("flat");
  expect(priceLabel("live")).toBe("giá đang khớp");
  expect(priceLabel("last")).toBe("giá quét cuối phiên");
  expect(priceLabel("close")).toBe("giá đóng cửa");
  expect(worldChange({ kind: "yield", change: -5.7 })).toBe("−6 bp");
  expect(worldChange({ kind: "price", change: -0.0555 })).toBe("−5,55%");
});

test("no negative zero, one minus sign, per-field world change", () => {
  expect(vnd(-0.4)).toBe("0");
  expect(vnd(-532809)).toBe("−532.809");
  expect(signed(-0.4)).toBe("0");
  expect(pct(-0.00001)).toBe("0,00%");
  expect(pct(0.00004)).toBe("0,00%");
  expect(pct(0)).toBe("0,00%");
  expect(tone(0.00004, 0.00005)).toBe("flat");
  expect(worldChange({ kind: "price", change: null, change_20: -0.0682 }, "change_20")).toBe("−6,82%");
});

test("pctTone is flat for a change that rounds to zero", () => {
  expect(pctTone(0.00004)).toBe("flat");
  expect(pctTone(-0.01)).toBe("down");
  expect(pctTone(null)).toBe("flat");
});

test("shares have no sign and stamps read Hanoi time from the string", () => {
  expect(share(0.8471)).toBe("84,7%");
  expect(share(0.333, 0)).toBe("33%");
  expect(share(null)).toBe("—");
  expect(stamp("2026-11-09T13:44+07:00")).toBe("13:44 ngày 09/11");
  expect(stamp("2026-11-06T16:34:18")).toBe("16:34 ngày 06/11");
  expect(stamp("2026-11-06")).toBe("06/11");
});
