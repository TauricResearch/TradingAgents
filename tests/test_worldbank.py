"""World Bank macro vendor for Viet Nam: alias resolution, annual point-in-time
filtering, the report's shape, failures the router reacts to, and its place
after FRED in the macro chain. The API is a fake here.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

import pytest

from tradingagents.dataflows import router
from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError
from tradingagents.dataflows.vendors import fred, worldbank
from tradingagents.default_config import DEFAULT_CONFIG


def _body(indicator="FP.CPI.TOTL.ZG", name="Inflation, consumer prices (annual %)", values=None, updated="2026-10-08"):
    values = values if values is not None else {2025: 3.31, 2024: 3.62, 2023: 3.25, 2022: 3.16, 2021: 1.83, 2020: None}
    rows = [{"indicator": {"id": indicator, "value": name}, "country": {"id": "VN", "value": "Viet Nam"},
             "date": str(year), "value": value} for year, value in values.items()]
    return [{"page": 1, "pages": 1, "lastupdated": updated}, rows]


def _response(status=200, body=None):
    return SimpleNamespace(status_code=status, json=lambda: body if body is not None else _body())


@pytest.mark.unit
@pytest.mark.parametrize("alias, indicator", [
    ("vn_cpi", "FP.CPI.TOTL.ZG"), ("VN GDP growth", "NY.GDP.MKTP.KD.ZG"), ("vn-lending-rate", "FR.INR.LEND"),
    ("vn_usd_vnd", "PA.NUS.FCRF"), ("WB:SL.UEM.TOTL.ZS", "SL.UEM.TOTL.ZS"),
])
def test_aliases_and_wb_ids_resolve(alias, indicator):
    assert worldbank.resolve(alias) == indicator


@pytest.mark.unit
@pytest.mark.parametrize("other", ["cpi", "fed_funds_rate", "CPIAUCSL", "bank of japan rate", "WB:"])
def test_fred_s_aliases_are_no_data_here_without_a_request(other):
    with mock.patch.object(worldbank.requests, "get", side_effect=AssertionError("no request expected")), \
         pytest.raises(NoMarketDataError):
        worldbank.get_macro_data(other, "2026-10-24")


@pytest.mark.unit
def test_a_live_run_reads_the_published_years_as_a_report():
    with mock.patch.object(worldbank.requests, "get", return_value=_response()) as get:
        out = worldbank.get_macro_data("vn_cpi", "2026-10-24", 365)
    assert out.startswith("## World Bank WDI: Inflation, consumer prices (annual %) (FP.CPI.TOTL.ZG), Viet Nam")
    assert "**Latest:** 3.31 (2025) | **Change from 2021 to 2025:** +1.48, from 1.83" in out
    assert "| 2025 | 3.31 |" in out and "| 2020 |" not in out       # a null value is skipped
    assert "WDI last updated 2026-10-08" in out
    assert get.call_args.args[0].endswith("/country/VNM/indicator/FP.CPI.TOTL.ZG")
    assert get.call_args.kwargs["params"]["format"] == "json"


@pytest.mark.unit
def test_a_past_run_is_served_only_the_years_published_by_then():
    with mock.patch.object(worldbank.requests, "get", return_value=_response()):
        out = worldbank.get_macro_data("vn_cpi", "2026-03-15")       # 2025 publishes on 2026-07-01
    assert "**Latest:** 3.62 (2024)" in out
    assert "_(2025 withheld: not published by 2026-03-15)_" in out
    with mock.patch.object(worldbank.requests, "get", return_value=_response()):
        july = worldbank.get_macro_data("vn_cpi", "2026-07-01")
    assert "**Latest:** 3.31 (2025)" in july and "withheld" not in july


@pytest.mark.unit
def test_a_run_before_any_published_year_says_so():
    with mock.patch.object(worldbank.requests, "get", return_value=_response()):
        out = worldbank.get_macro_data("vn_cpi", "2021-01-01")
    assert "No value published by 2021-01-01; the latest the WDI holds is 2025." in out


@pytest.mark.unit
def test_an_unknown_wb_indicator_is_no_data():
    body = [{"message": [{"id": "120", "key": "Invalid value", "value": "The provided parameter value is not valid"}]}]
    with mock.patch.object(worldbank.requests, "get", return_value=_response(body=body)), \
         pytest.raises(NoMarketDataError, match="not valid"):
        worldbank.get_macro_data("WB:NOPE", "2026-10-24")


@pytest.mark.unit
def test_outages_are_unavailable():
    with mock.patch.object(worldbank.requests, "get", return_value=_response(status=503)), \
         pytest.raises(VendorUnavailableError):
        worldbank.get_macro_data("vn_cpi", "2026-10-24")
    with mock.patch.object(worldbank.requests, "get", side_effect=worldbank.requests.ConnectionError("down")), \
         pytest.raises(VendorUnavailableError):
        worldbank.get_macro_data("vn_cpi", "2026-10-24")


@pytest.mark.unit
def test_the_world_bank_follows_fred_in_the_macro_chain(monkeypatch):
    assert DEFAULT_CONFIG["data_vendors"]["macro_data"] == "fred,worldbank"
    assert set(router.VENDOR_METHODS["get_macro_indicators"]) == {"fred", "worldbank"}
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with mock.patch.object(worldbank.requests, "get", return_value=_response()):
        out = router.route_to_vendor("get_macro_indicators", "vn_cpi", "2026-10-24", 365)
    assert out.startswith("## World Bank WDI")
    # A FRED alias stays FRED's: without a key the chain reports the vendors, never the World Bank's no-data.
    out = router.route_to_vendor("get_macro_indicators", "cpi", "2026-10-24", 365)
    assert "DATA_UNAVAILABLE" in out and "FRED_API_KEY" in out
    assert isinstance(fred.FredNotConfiguredError("x"), ValueError)


@pytest.mark.unit
def test_fred_steps_aside_for_a_vietnamese_alias_without_a_request(monkeypatch):
    monkeypatch.setenv("FRED_API_KEY", "key")
    with mock.patch.object(fred, "_request", side_effect=AssertionError("no FRED request expected")), \
         pytest.raises(NoMarketDataError):
        fred.get_macro_data("vn_cpi", "2026-10-24")
