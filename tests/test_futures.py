"""VN30 index futures: the contract calendar and codes, the asset type and its
analysts, the instrument context, prices and the contract snapshot through
vnstock, the benchmark and closes for settlement, the F319 threads, and the
derivative sub-account in the book. Every source is a fake.
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from unittest import mock

import pandas as pd
import pytest

from cli.models import AnalystType, AssetType
from cli.prompts import detect_asset_type, filter_analysts_for_asset_type
from tradingagents.agents.context import build_instrument_context
from tradingagents.dataflows import router
from tradingagents.dataflows.errors import NoMarketDataError
from tradingagents.dataflows.vendors import f319, tcbs, vnnews, vnstock_source as vs
from tradingagents.memory import settlement

# --- the contract calendar ----------------------------------------------------------------

@pytest.mark.unit
@pytest.mark.parametrize("contract, hnx, expiry", [
    ("VN30F2611", "41I1GB000", date(2026, 11, 19)),   # as TCBS lists them
    ("VN30F2612", "41I1GC000", date(2026, 12, 17)),
    ("VN30F2703", "41I1H3000", date(2027, 3, 18)),
    ("VN30F2706", "41I1H6000", date(2027, 6, 17)),
    ("VN30F2501", "41I1F1000", date(2025, 1, 16)),
])
def test_a_contract_s_code_gives_its_hnx_code_and_third_thursday_expiry(contract, hnx, expiry):
    assert tcbs.hnx_from_contract(contract) == hnx
    assert tcbs.contract_from_hnx(hnx) == contract
    facts = tcbs.contract_facts(contract, today=date(2026, 10, 26))
    assert facts["expiry"] == expiry and facts["hnx_code"] == hnx
    assert facts["days_to_expiry"] == (expiry - date(2026, 10, 26)).days


@pytest.mark.unit
def test_aliases_and_other_codes_have_no_fixed_expiry():
    assert tcbs.contract_facts("VN30F1M") is None
    assert tcbs.contract_from_hnx("41I2GB000") is None      # not the VN30 family
    assert tcbs.hnx_from_contract("VN30F2613") is None


@pytest.mark.unit
@pytest.mark.parametrize("symbol, kind", [("VN30F1M", "futures"), ("vn30f2q", "futures"), ("VN30F2611", "futures"),
                                          ("VN30", "index"), ("FPT.VN", "stock")])
def test_futures_symbols_are_their_own_kind(symbol, kind):
    assert tcbs.vn_symbol(symbol)[1] == kind


@pytest.mark.unit
def test_the_contract_list_from_tcbs_is_read_by_expiry(monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", "jwt")
    body = {"data": [
        {"symbol": "41I1GC000", "matchPrice": 1891.0, "openVol": 1523, "expiryDate": "20261217", "totalVol": 371},
        {"symbol": "41I1GB000", "matchPrice": 1892.2, "openVol": 29407, "expiryDate": "20261119", "totalVol": 175306,
         "buyForeignQtty": 2833, "sellForeignQtty": 4618, "change": -17.8, "changePercent": -0.93},
        {"symbol": "41I2GB000", "matchPrice": 1.0, "expiryDate": "20261119"},
    ]}
    with mock.patch.object(tcbs.requests, "get", return_value=SimpleNamespace(status_code=200, json=lambda: body)):
        contracts = tcbs.futures_contracts()
    assert [c["contract"] for c in contracts] == ["VN30F2611", "VN30F2612"]
    assert contracts[0]["open_interest"] == 29407 and contracts[0]["foreign_sell"] == 4618


# --- the asset type ---------------------------------------------------------------------------

@pytest.mark.unit
def test_a_future_is_detected_and_runs_without_the_fundamentals_analyst():
    assert detect_asset_type("VN30F1M") is AssetType.FUTURES
    assert detect_asset_type("VN30F2611") is AssetType.FUTURES
    assert detect_asset_type("FPT.VN") is AssetType.STOCK
    assert AnalystType.FUNDAMENTALS not in filter_analysts_for_asset_type(list(AnalystType), AssetType.FUTURES)
    assert AnalystType.MARKET in filter_analysts_for_asset_type(list(AnalystType), AssetType.FUTURES)


@pytest.mark.unit
def test_the_instrument_context_states_the_contract_terms():
    context = build_instrument_context("VN30F1M", "futures")
    assert "contract to analyze is `VN30F1M`" in context
    assert "cash-settled on the VN30 index" in context and "100,000 VND" in context
    assert "Sell rating means short" in context and "company fundamentals as absent" in context
    assert "crypto" not in build_instrument_context("VN30F1M", "futures")


# --- prices and the snapshot through vnstock -------------------------------------------------

QUOTE = pd.DataFrame([{"symbol": "41I1GB000", "exchange": "HNX", "reference_price": 1910.0, "ceiling_price": 2043.7,
                       "floor_price": 1776.3, "open_price": 1905.0, "high_price": 1912.0, "low_price": 1891.0,
                       "close_price": 1892.2, "total_volume": 175306, "bid_price_1": 1892.1, "ask_price_1": 1892.2,
                       "basis": 2.67, "open_interest": 29407, "foreign_buy_volume": 2833, "foreign_sell_volume": 4618}])
BARS = pd.DataFrame({"time": pd.to_datetime(["2026-10-23 07:00:00+07:00", "2026-10-26 07:00:00+07:00"]),
                     "open": [1889.0, 1905.0], "high": [1913.2, 1912.0], "low": [1885.2, 1891.0],
                     "close": [1910.0, 1892.2], "volume": [172647, 175306]})


@pytest.fixture
def futures_library(monkeypatch):
    calls = []

    class Futures:
        def __init__(self, code):
            calls.append(code)

        def ohlcv(self, start, end):
            return BARS

        def quote(self):
            return QUOTE

    library = SimpleNamespace(Market=lambda: SimpleNamespace(futures=Futures, equity=lambda c: pytest.fail("equity path")),
                              login=lambda key: None)
    monkeypatch.setattr(vs, "_vnstock", lambda: library)
    monkeypatch.setattr(vs, "_exceptions", lambda: None)
    return calls


@pytest.mark.unit
def test_futures_prices_come_in_points_with_the_contract_snapshot(futures_library, monkeypatch):
    monkeypatch.setattr(vs, "is_historical", lambda d: False)
    monkeypatch.setattr(tcbs, "contract_facts", lambda c, today=None: {"contract": c, "hnx_code": "41I1GB000",
                                                                       "expiry": date(2026, 11, 19), "days_to_expiry": 24})
    out = vs.get_stock_data("VN30F1M", "2026-10-20", "2026-10-26")
    assert out.startswith("# VN30 index futures data for VN30F1M")
    assert "index points, 1 point = 100,000 VND" in out and "2026-10-26,1905.0,1912.0,1891.0,1892.2,175306" in out
    assert "contract VN30F2611 (HNX 41I1GB000)" in out and "Expiry (last trading day): 2026-11-19, 24 days away" in out
    assert "Basis (future minus VN30 index): 2.67 points (contango, future above spot)" in out
    assert "Open interest: 29,407 contracts" in out and "Foreign buy / sell today: 2,833 / 4,618" in out
    assert futures_library == ["VN30F1M", "VN30F1M"]


@pytest.mark.unit
def test_a_past_window_carries_no_live_snapshot(futures_library):
    out = vs.get_stock_data("VN30F2611", "2026-10-20", "2026-10-23")
    assert "2026-10-23,1889.0" in out and "Basis" not in out
    assert "withheld" in vs.get_fundamentals("VN30F2611", "2026-10-23")


@pytest.mark.unit
def test_indicators_compute_over_the_future_s_bars(futures_library):
    out = vs.get_indicators("VN30F1M", "close_10_ema", "2026-10-26", 2)
    assert out.startswith("## close_10_ema values from") and "2026-10-26:" in out


@pytest.mark.unit
def test_tcbs_hands_a_future_s_prices_to_vnstock(futures_library, monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", "jwt")
    with mock.patch.object(tcbs.requests, "get", side_effect=AssertionError("TCBS must not be asked for bars")):
        with pytest.raises(NoMarketDataError, match="vnstock does"):
            tcbs.get_stock_data("VN30F1M", "2026-10-20", "2026-10-26")
        monkeypatch.setattr(vs, "is_historical", lambda d: True)
        out = router.route_to_vendor("get_stock_data", "VN30F1M", "2026-10-20", "2026-10-26")
    assert out.startswith("# VN30 index futures data")


# --- the sources that do not apply ---------------------------------------------------------------

@pytest.mark.unit
def test_a_future_has_no_company_news_and_its_forum_threads_are_the_derivatives_ones():
    with pytest.raises(NoMarketDataError):
        vnnews.get_news("VN30F1M", "2026-10-20", "2026-10-26")
    assert f319.mentions("Phái sinh: đánh VN30F1M tháng 11", "VN30F1M")
    assert f319.mentions("PHÁI SINH - Chiến thuật du kích", "VN30F2611")
    assert not f319.mentions("Hòa Phát (HPG)", "VN30F1M")
    assert tcbs.listing_code("VN30F1M") == "VN30F1M"


# --- settlement -------------------------------------------------------------------------------------

@pytest.mark.unit
def test_a_future_settles_on_vnstock_closes_against_the_vn30_etf(monkeypatch):
    from tradingagents.default_config import DEFAULT_CONFIG

    assert settlement.resolve_benchmark("VN30F1M", DEFAULT_CONFIG) == "E1VFVN30.VN"
    seen = {}
    monkeypatch.setattr(vs, "fetch_bars", lambda code, start, end, kind="stock": seen.update(code=code, kind=kind, end=end)
                        or pd.DataFrame({"Date": pd.to_datetime(["2026-10-23", "2026-10-26"]), "Close": [1910.0, 1892.2]}))
    closes = settlement.get_closes("VN30F1M", "2026-10-20", "2026-10-27")
    assert list(closes) == [1910.0, 1892.2] and seen == {"code": "VN30F1M", "kind": "futures", "end": "2026-10-26"}


# --- the derivative sub-account in the book -------------------------------------------------------

@pytest.mark.unit
def test_the_derivative_sub_account_s_positions_join_the_book(monkeypatch):
    import base64
    import json

    part = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).rstrip(b"=").decode()  # noqa: E731
    monkeypatch.setenv("TCBS_TOKEN", f"{part({})}.{part({'custodyID': '105C000001', 'exp': 1800000000})}.s")
    monkeypatch.delenv("TCBS_ACCOUNT_NO", raising=False)
    profile = {"bankSubAccounts": [{"accountNo": "0001N1", "accountType": "NORMAL", "accountName": "T", "status": "1"},
                                   {"accountNo": "105C0001D", "accountType": "DERIVATIVE", "accountName": "PS", "status": "1"}]}

    def get(url, params=None, timeout=None, headers=None):
        body = {}
        if "/get-profile/" in url:
            body = profile
        elif url.endswith("/accounts/0001N1/se"):
            body = {"stock": []}
        elif url.endswith("/accounts/0001N1/cashInvestments"):
            body = {"data": [{"cashBalance": 1_000_000}]}
        elif url.endswith("/khronos/v1/account/status"):
            body = {"rc": "1", "data": {"cash": 50_000_000, "avaiCash": 30_000_000, "im": 18_000_000, "vm": -500_000,
                                        "mrRequire": 18_000_000}}
        elif url.endswith("/khronos/v1/account/portfolio/status"):
            body = {"rc": "1", "data": [{"symbol": "41I1GB000", "side": "S", "receive": 0, "deliver": 2, "net": -2,
                                         "lastPrice": 1892.2, "avg_remain": 1900.0, "vmValue": 1_560_000,
                                         "mrValue": 18_000_000, "duedate": "20261119"}]}
        return SimpleNamespace(status_code=200, json=lambda: body)

    with mock.patch.object(tcbs.requests, "get", get):
        data = tcbs.book()
        book = tcbs.portfolio()
    assert data["derivatives"]["cash"] == 50_000_000 and data["derivatives"]["positions"][0]["symbol"] == "VN30F2611"
    short = book.position_in("VN30F2611")
    assert short.quantity == -2 and short.average_price == 1900.0        # a net short, in contracts
    assert "Current position in VN30F2611: -2 units, average price 1,900.00" in book.render("VN30F2611")
