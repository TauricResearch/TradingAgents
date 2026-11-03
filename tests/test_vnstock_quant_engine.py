"""vnstock_quant computes the Vietnamese indicators and ratios when it will, and
steps aside (not installed, a higher tier, the day's trial spent) for the code that
computed them before. The library is a fake here."""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from tradingagents.dataflows.vendors import vnstock_quant_engine as quant, vnstock_source as vs


class VnstockQuantError(Exception):
    pass


class TierRequiredError(VnstockQuantError):
    pass


class QuotaExceededError(VnstockQuantError):
    pass


class AuthError(VnstockQuantError):
    pass


class ReleaseExpiredError(VnstockQuantError):
    pass


DAYS = pd.to_datetime(["2026-10-28", "2026-10-29", "2026-10-30"])
BARS = pd.DataFrame({"Date": DAYS, "Open": [1.0, 2.0, 3.0], "High": [1.5, 2.5, 3.5], "Low": [0.5, 1.5, 2.5],
                     "Close": [1.0, 2.0, 3.0], "Volume": [100, 200, 300]})


class _Fake:
    def __init__(self):
        self.calls = []
        self.refuse = None
        self.VnstockQuantError = VnstockQuantError
        self.QuotaExceededError = QuotaExceededError
        self.AuthError = AuthError
        self.ReleaseExpiredError = ReleaseExpiredError
        self.fa = SimpleNamespace(Dataset=SimpleNamespace(from_frames=self._from_frames), ratios=self._ratios)
        self.table = None

    def compute(self, frame, name, **params):
        self.calls.append((name, params))
        if self.refuse:
            raise self.refuse
        assert list(frame.columns) == ["open", "high", "low", "close", "volume"]
        if name == "macd":
            return pd.DataFrame({"MACD_12_26_9": [None, 0.5, 0.6], "MACDh_12_26_9": [None, 0.1, 0.2],
                                 "MACDs_12_26_9": [None, 0.4, 0.4]}, index=frame.index)
        return frame["close"] * 10

    def _from_frames(self, statements, prices=None, as_of=None):
        self.calls.append(("from_frames", prices))
        return statements

    def _ratios(self, data, ids=None, period="quarter"):
        if self.refuse:
            raise self.refuse
        return self.table


@pytest.fixture
def lib(monkeypatch):
    library = _Fake()
    monkeypatch.setattr(quant, "_library", lambda: None if quant._stopped else library)
    return library


@pytest.mark.unit
def test_an_indicator_is_computed_by_vnstock_quant(lib):
    values = quant.indicator_values("FPT", "close_50_sma", "2026-10-30", BARS)
    assert values == {"2026-10-28": "10.0", "2026-10-29": "20.0", "2026-10-30": "30.0"}
    assert lib.calls == [("sma", {"length": 50})]


@pytest.mark.unit
def test_macd_s_three_lines_are_one_computation(lib):
    assert quant.indicator_values("FPT", "macd", "2026-10-30", BARS)["2026-10-29"] == "0.5"
    assert quant.indicator_values("FPT", "macdh", "2026-10-30", BARS) == {
        "2026-10-28": "N/A", "2026-10-29": "0.1", "2026-10-30": "0.2"}
    assert quant.indicator_values("FPT", "macds", "2026-10-30", BARS)["2026-10-30"] == "0.4"
    assert [c[0] for c in lib.calls] == ["macd"]


@pytest.mark.unit
def test_an_indicator_beyond_the_tier_is_left_to_stockstats(lib):
    lib.refuse = TierRequiredError("mfi needs Silver")
    assert quant.indicator_values("FPT", "mfi", "2026-10-30", BARS) is None
    assert quant.available()  # a tier refusal is for that indicator only


@pytest.mark.unit
def test_a_spent_trial_stops_vnstock_quant_for_the_run(lib):
    lib.refuse = QuotaExceededError("30 a day")
    assert quant.indicator_values("FPT", "rsi", "2026-10-30", BARS) is None
    assert not quant.available()
    assert quant.indicator_values("FPT", "atr", "2026-10-30", BARS) is None and len(lib.calls) == 1


@pytest.mark.unit
def test_an_unknown_indicator_is_not_asked_for(lib):
    assert quant.indicator_values("FPT", "kdjk", "2026-10-30", BARS) is None and lib.calls == []


@pytest.mark.unit
def test_the_vendor_s_indicators_come_from_vnstock_quant(lib, monkeypatch):
    loads = []
    monkeypatch.setattr(vs, "load_ohlcv", lambda sym, as_of: loads.append(sym) or BARS)
    out = vs.get_indicators("FPT.VN", "close_10_ema", "2026-10-30", 2)
    assert "2026-10-30: 30.0" in out and "2026-10-29: 20.0" in out and loads == ["FPT.VN"]


@pytest.mark.unit
def test_the_vendor_falls_back_to_stockstats_reading_the_bars_once(lib, monkeypatch):
    lib.refuse = TierRequiredError("vwma needs Silver")
    loads = []
    monkeypatch.setattr(vs, "load_ohlcv", lambda sym, as_of: loads.append(sym) or BARS.copy())
    out = vs.get_indicators("FPT", "vwma", "2026-10-30", 1)
    assert "## vwma values" in out and "2026-10-30: " in out and loads == ["FPT"]


RATIO_TABLE = pd.DataFrame([
    {"symbol": "FPT", "period": "2026-Q2", "id": "RT_VALUE_PE", "value": 20.0, "unit": "times", "reason": None},
    {"symbol": "FPT", "period": "2026-Q3", "id": "RT_VALUE_PE", "value": 9.2017, "unit": "times", "reason": None},
    {"symbol": "FPT", "period": "2026-Q3", "id": "RT_VALUE_EPS", "value": 5455.5, "unit": "VND/share", "reason": None},
    {"symbol": "FPT", "period": "2026-Q3", "id": "RT_PRT_ROE", "value": 0.2436, "unit": "ratio", "reason": None},
    {"symbol": "FPT", "period": "2026-Q3", "id": "RT_LQD_CR", "value": float("nan"), "unit": "times",
     "reason": "MISSING_INPUT:BS_CURRENT_ASSETS"},
])
RATIO_TABLE.attrs["dictionary"] = {"RT_VALUE_PE": {"name_en": "Price to earnings"},
                                   "RT_VALUE_EPS": {"name_en": "Earnings per share"},
                                   "RT_PRT_ROE": {"name_en": "Return on equity"},
                                   "RT_LQD_CR": {"name_en": "Current ratio"}}
STATEMENT = pd.DataFrame({"period": ["2026-Q3"], "id": ["IS_NET_REVENUE"], "value": [1.0]})


@pytest.mark.unit
def test_ratios_are_the_latest_quarter_s(lib):
    lib.table = RATIO_TABLE
    lines = quant.ratio_lines("FPT", STATEMENT, STATEMENT, 50_200.0, 1_000.0, "2026-10-30")
    assert lines == ["Ratios for 2026-Q3, trailing four quarters (computed by vnstock_quant):",
                     "Price to earnings: 9.20", "Earnings per share: 5,456 VND/share", "Return on equity: 24.4%",
                     "Current ratio: n/a (MISSING_INPUT:BS_CURRENT_ASSETS)"]
    prices = lib.calls[0][1]["FPT"]
    assert prices["close"].tolist() == [50_200.0] and prices["total_shares"].tolist() == [1_000.0]
    assert prices["time"].tolist() == [pd.Timestamp("2026-10-30")]


@pytest.mark.unit
def test_ratios_without_a_price_are_still_asked_for(lib):
    lib.table = RATIO_TABLE
    assert quant.ratio_lines("FPT", STATEMENT, STATEMENT, None, None) is not None
    assert lib.calls[0][1] is None


@pytest.mark.unit
def test_ratios_refused_leave_the_vendor_s_own_arithmetic(lib):
    lib.refuse = TierRequiredError("scope")
    assert quant.ratio_lines("FPT", STATEMENT, STATEMENT, 1.0, 1.0) is None


@pytest.mark.unit
def test_nothing_is_computed_without_the_library():
    assert not quant.available()
    assert quant.indicator_values("FPT", "rsi", "2026-10-30", BARS) is None
    assert quant.ratio_lines("FPT", STATEMENT, STATEMENT, 1.0, 1.0) is None


@pytest.mark.unit
def test_tcbs_indicators_come_from_vnstock_quant_too(lib, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    monkeypatch.setattr(tcbs, "load_ohlcv", lambda sym, as_of: BARS)
    out = tcbs.get_indicators("FPT", "rsi", "2026-10-30", 1)
    assert "2026-10-30: 30.0" in out and lib.calls == [("rsi", {"length": 14})]
