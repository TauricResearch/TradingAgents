"""vnstock vendor: Vietnamese statements limited to the periods filed by the run's
date, the company overview, and the ways the vendor steps aside (not installed,
guest tier, another market's symbol). The library is a fake here.
"""

from __future__ import annotations

import os
from datetime import date
from types import SimpleNamespace
from unittest import mock

import pandas as pd
import pytest

from tradingagents.dataflows import router
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import vnstock_source as vs
from tradingagents.default_config import DEFAULT_CONFIG


class _Err(Exception):
    pass


class EntitlementError(_Err):
    pass


class UnsupportedError(_Err):
    pass


class NetworkError(_Err):
    pass


class InputError(_Err):
    pass


class AuthError(_Err):
    pass


ERRORS = SimpleNamespace(VnstockError=_Err, EntitlementError=EntitlementError, UnsupportedError=UnsupportedError,
                         NetworkError=NetworkError, InputError=InputError, AuthError=AuthError)


def _long(rows):
    """A statement in vnstock's long format: one row per metric per period."""
    return pd.DataFrame([{"period": p, "id": f"IS_{n.upper()}", "name": n, "order": 1, "level": 1,
                          "unit": "VNĐ", "value": v} for p, n, v in rows])


INCOME = _long([
    ("2026-Q3", "Net revenue", 17_000), ("2026-Q3", "Net profit", 2_500),
    ("2026-Q2", "Net revenue", 16_000), ("2026-Q2", "Net profit", 2_300),
    ("2026-Q1", "Net revenue", 15_000), ("2026-Q1", "Net profit", 2_100),
    ("2025-Q4", "Net revenue", 14_000), ("2025-Q4", "Net profit", 2_000),
])

OVERVIEW = pd.DataFrame([{"symbol": "FPT", "name": "FPT Corporation", "short_name": "FPT", "sector": "Technology",
                          "profile": "Vietnam's largest IT services company.", "listing_date": "2006-12-13",
                          "issued_share": 1_470_000_000}])


class _Fake:
    """A stand-in for the vnstock module."""

    def __init__(self, statement=INCOME, overview=OVERVIEW, bars=None, ratio=None):
        ratio = EntitlementError("guest") if ratio is None else ratio
        self.calls = []
        self._statement, self._overview, self._bars, self._ratio = statement, overview, bars, ratio

    def login(self, key):
        self.calls.append(("login", key))

    def Fundamental(self):
        fake = self

        class Equity:
            def __init__(self, code):
                self.code = code

            def income_statement(self, **kw):
                fake.calls.append(("income_statement", self.code, kw))
                if isinstance(fake._statement, Exception):
                    raise fake._statement
                return fake._statement

            balance_sheet = cash_flow = income_statement

            def ratio(self, **kw):
                if isinstance(fake._ratio, Exception):
                    raise fake._ratio
                return fake._ratio

        return SimpleNamespace(equity=Equity)

    def Reference(self):
        fake = self
        return SimpleNamespace(company=lambda code: SimpleNamespace(
            overview=lambda lang="vi": fake._overview,
            insider_trading=lambda: pd.DataFrame()))

    def Market(self):
        fake = self
        return SimpleNamespace(equity=lambda code: SimpleNamespace(
            ohlcv=lambda start, end: fake._bars))


@pytest.fixture
def fake(monkeypatch):
    library = _Fake()
    monkeypatch.setattr(vs, "_vnstock", lambda: library)
    monkeypatch.setattr(vs, "_exceptions", lambda: ERRORS)
    monkeypatch.delenv("VNSTOCK_API_KEY", raising=False)
    return library


# --- periods -------------------------------------------------------------------------

@pytest.mark.unit
@pytest.mark.parametrize("period, end, filed_by", [
    ("2026-Q1", date(2026, 3, 31), date(2026, 4, 30)),    # 30 days after a quarter
    ("2026-Q2", date(2026, 6, 30), date(2026, 8, 14)),    # 45 days: the reviewed half year
    ("2026-Q4", date(2026, 12, 31), date(2027, 1, 30)),
    ("2025", date(2025, 12, 31), date(2026, 3, 31)),      # 90 days: the audited year
])
def test_a_period_s_end_and_filing_deadline(period, end, filed_by):
    assert vs.period_end(period) == end
    assert vs.published_by(period) == filed_by


@pytest.mark.unit
def test_an_unreadable_period_has_no_deadline():
    assert vs.period_end("Q3 2026") is None and vs.published_by("latest") is None


# --- statements ----------------------------------------------------------------------

@pytest.mark.unit
def test_a_run_dated_today_reads_every_period_as_a_table(fake):
    out = vs.get_income_statement("FPT.VN", "quarterly", None)
    assert out.startswith("# Income Statement data for FPT (quarterly, vnstock; values in VNĐ)")
    assert "name,2026-Q3,2026-Q2,2026-Q1,2025-Q4" in out
    assert "Net revenue,17000,16000,15000,14000" in out
    assert fake.calls[-1] == ("income_statement", "FPT", {"period": "quarter", "lang": "en", "format": "long"})


@pytest.mark.unit
def test_a_past_run_reads_only_the_periods_filed_by_its_date(fake):
    out = vs.get_income_statement("FPT", "quarterly", "2026-08-01")
    # 2026-Q2 (half year) is due 2026-08-14 and 2026-Q3 later; Q1 and 2025-Q4 were on file.
    assert "name,2026-Q1,2025-Q4" in out and "2026-Q2" not in out.split("\n")[-3]
    assert "Circular 96/2020" in out and "had passed by 2026-08-01" in out
    with pytest.raises(NoMarketDataError, match="on file by 2025-01-15"):
        vs.get_income_statement("FPT", "quarterly", "2025-01-15")


@pytest.mark.unit
def test_an_annual_statement_is_asked_for_by_year(fake):
    vs.get_balance_sheet("FPT", "annual", None)
    assert fake.calls[-1][2]["period"] == "year"


@pytest.mark.unit
def test_the_guest_tier_is_reported_as_not_configured_with_the_key_hint(fake):
    fake._statement = EntitlementError("không thuộc quyền của cấp Khách")
    with pytest.raises(VendorNotConfiguredError, match="VNSTOCK_API_KEY"):
        vs.get_cashflow("FPT", "quarterly", None)


@pytest.mark.unit
def test_a_keyed_account_below_the_needed_tier_is_told_which_tier(fake, monkeypatch):
    monkeypatch.setenv("VNSTOCK_API_KEY", "vn-key")
    fake._statement = EntitlementError("không thuộc quyền của cấp Cộng đồng")
    with pytest.raises(VendorNotConfiguredError, match="Sponsor tier"):
        vs.get_cashflow("FPT", "quarterly", None)


@pytest.mark.unit
def test_source_failures_are_unavailable_and_bad_input_is_no_data(fake):
    fake._statement = NetworkError("timeout")
    with pytest.raises(VendorUnavailableError):
        vs.get_income_statement("FPT", "quarterly", None)
    fake._statement = InputError("unknown symbol")
    with pytest.raises(NoMarketDataError):
        vs.get_income_statement("FPT", "quarterly", None)
    fake._statement = pd.DataFrame()
    with pytest.raises(NoMarketDataError):
        vs.get_income_statement("FPT", "quarterly", None)


@pytest.mark.unit
def test_the_key_is_used_once_per_process(monkeypatch):
    monkeypatch.setattr(vs, "_signed_in", False)
    monkeypatch.setenv("VNSTOCK_API_KEY", "vn-key")
    library = _Fake()
    with mock.patch.dict("sys.modules", {"vnstock": library}):
        assert vs._vnstock() is library
        vs._vnstock()
    assert library.calls == [("login", "vn-key")]


@pytest.mark.unit
def test_an_empty_key_in_the_environment_is_unset_so_the_guest_tier_serves(monkeypatch):
    monkeypatch.setattr(vs, "_signed_in", False)
    monkeypatch.setenv("VNSTOCK_API_KEY", "   ")
    library = _Fake()
    with mock.patch.dict("sys.modules", {"vnstock": library}):
        vs._vnstock()
    assert "VNSTOCK_API_KEY" not in os.environ and library.calls == []


@pytest.mark.unit
def test_a_refused_key_is_not_configured(fake):
    fake._statement = AuthError("Biến môi trường VNSTOCK_API_KEY đang trống")
    with pytest.raises(VendorNotConfiguredError, match="VNSTOCK_API_KEY"):
        vs.get_income_statement("FPT", "quarterly", None)


@pytest.mark.unit
def test_without_the_library_the_vendor_is_not_configured(monkeypatch):
    monkeypatch.setattr(vs, "_signed_in", False)
    with mock.patch.dict("sys.modules", {"vnstock": None}), pytest.raises(VendorNotConfiguredError, match="pip install"):
        vs._vnstock()


@pytest.mark.unit
@pytest.mark.parametrize("symbol", ["AAPL.US", "0700.HK", "GC=F", "^VNINDEX"])
def test_other_markets_and_indices_are_no_data_without_a_request(fake, symbol):
    with pytest.raises(NoMarketDataError):
        vs.get_income_statement(symbol, "quarterly", None)
    assert fake.calls == []


# --- the company -------------------------------------------------------------------------

@pytest.fixture
def priced(monkeypatch):
    """A price and share count from TCBS, and Yahoo's ratios, both fakes."""
    monkeypatch.setattr(vs, "_price_and_shares", lambda code: (60.0, 10.0, "TCBS"))
    monkeypatch.setattr(vs, "_yahoo_ratios", lambda code: {"trailingPE": 14.5, "priceToBook": 3.1, "trailingEps": 4.1,
                                                            "returnOnEquity": 0.2, "bookValue": 19.0})


# Real row labels, as the valuation reads them; one frame serves as both statements here.
STATEMENT = _long([(p, "Net Profit After Tax", v) for p, v in
                   zip(["2026-Q3", "2026-Q2", "2026-Q1", "2025-Q4", "2025-Q3"], [12, 11, 10, 9, 8])]
                  + [("2026-Q3", "Owners Equity", 200), ("2026-Q2", "Owners Equity", 190)])


@pytest.mark.unit
def test_fundamentals_today_is_the_overview_with_computed_valuation(fake, priced):
    fake._statement = STATEMENT
    out = vs.get_fundamentals("FPT.VN", None)
    assert out.startswith("# Company Fundamentals for FPT (vnstock)")
    assert "Name: FPT Corporation" in out and "Sector: Technology" in out and "Issued Share: 1,470,000,000" in out
    # The four quarters of INCOME sum to 42, equity is 200 (no BALANCE here: the fake has none).
    assert "Valuation (computed from statements filed through 2026-Q3" in out
    assert "market cap: 600 VND" in out and "Net profit, trailing 4 quarters (parent shareholders): 42 VND" in out
    assert "P/E (TTM): 14.3" in out and "EPS (TTM): 4 VND" in out and "P/B: 3.00" in out and "ROE (TTM): 21.0%" in out
    assert "Yahoo Finance, trailing, for comparison: P/E 14.5; P/B 3.10; EPS 4 VND; ROE 20.0%" in out
    assert "Sponsor tier" in out and "VNSTOCK_API_KEY" not in out


@pytest.mark.unit
def test_fundamentals_lists_the_latest_ratios_when_served(fake):
    fake._ratio = _long([("2026-Q2", "P/E", 20.5), ("2026-Q3", "P/E", 21.0), ("2026-Q3", "ROE", 0.27)])
    out = vs.get_fundamentals("FPT", None)
    assert "Ratios for 2026-Q3:" in out and "P/E: 21.0" in out and "ROE: 0.27" in out and "20.5" not in out


@pytest.mark.unit
def test_fundamentals_in_the_past_are_withheld_without_a_request(fake):
    out = vs.get_fundamentals("FPT", "2024-01-02")
    assert "withheld" in out and fake.calls == []


# --- prices --------------------------------------------------------------------------------

@pytest.mark.unit
def test_bars_are_read_in_hanoi_dates(fake):
    fake._bars = pd.DataFrame({
        "time": pd.to_datetime(["2026-10-20 07:00:00+07:00", "2026-10-21 07:00:00+07:00"]),
        "open": [57.0, 57.5], "high": [58.0, 58.2], "low": [56.5, 57.0], "close": [57.5, 58.0],
        "volume": [5_000_000, 6_000_000],
    })
    out = vs.get_stock_data("FPT.VN", "2026-10-20", "2026-10-21")
    assert "thousand VND" in out and "2026-10-20,57.0,58.0,56.5,57.5,5000000" in out


# --- in the chain ---------------------------------------------------------------------------

@pytest.mark.unit
def test_vnstock_sits_between_the_us_filings_and_yahoo():
    vendors = DEFAULT_CONFIG["data_vendors"]
    assert vendors["fundamental_data"] == "sec_edgar,vnstock,yfinance"
    assert vendors["core_stock_apis"] == "tcbs,vnstock,yfinance"
    for method in ("get_income_statement", "get_balance_sheet", "get_cashflow", "get_fundamentals",
                   "get_insider_transactions", "get_stock_data", "get_indicators"):
        assert "vnstock" in router.VENDOR_METHODS[method]


@pytest.mark.unit
def test_a_vietnamese_statement_passes_sec_edgar_and_reaches_vnstock(fake, monkeypatch):
    monkeypatch.setitem(router.VENDOR_METHODS["get_income_statement"], "sec_edgar",
                        lambda t, f, d: (_ for _ in ()).throw(NoMarketDataError(t, t, "no CIK")))
    monkeypatch.setitem(router.VENDOR_METHODS["get_income_statement"], "yfinance",
                        lambda t, f, d: pytest.fail("Yahoo must not be reached"))
    out = router.route_to_vendor("get_income_statement", "FPT.VN", "quarterly", None)
    assert out.startswith("# Income Statement data for FPT")
