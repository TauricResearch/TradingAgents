"""TCBS vendor: Vietnamese symbols, bars as point-in-time OHLCV, the day's quote,
the sign-in, and its place in the vendor chain.

Every TCBS answer is a fake here; nothing reaches the network.
"""

from __future__ import annotations

import copy
import json
import stat
from datetime import datetime, timedelta
from unittest import mock

import pandas as pd
import pytest
from typer.testing import CliRunner

import tradingagents.dataflows.config as config_module
import tradingagents.default_config as default_config
from tradingagents.dataflows import router
from tradingagents.dataflows.config import set_config
from tradingagents.dataflows.errors import (
    NoMarketDataError,
    VendorNotConfiguredError,
    VendorUnavailableError,
)
from tradingagents.dataflows.vendors import tcbs

TODAY = datetime.now().strftime("%Y-%m-%d")


def _bars(days: int, end: datetime | None = None, price: float = 100_000.0) -> dict:
    """``days`` weekday bars ending at ``end`` (today by default), as TCBS answers."""
    end = end or datetime.now()
    rows, day = [], end
    while len(rows) < days:
        if day.weekday() < 5:
            rows.append({"open": price, "high": price * 1.02, "low": price * 0.98, "close": price,
                         "volume": 1_000_000, "tradingDate": day.strftime("%Y-%m-%dT00:00:00.000Z")})
            price -= 100
        day -= timedelta(days=1)
    return {"ticker": "FPT", "data": list(reversed(rows))}


QUOTE = {"tradingDate": "24/10/2026", "data": [{
    "symbol": "FPT", "ceilPrice": 107_000, "floorPrice": 93_000, "refPrice": 100_000,
    "matchPrice": 101_500, "change": 1_500, "changePercent": 1.5, "open": 100_500, "high": 102_000,
    "low": 100_000, "avg": 101_200, "totalVol": 3_200_000, "totalVal": 323_840_000_000,
    "bidPrice01": 101_400, "bidQtty01": 5_000, "offerPrice01": 101_500, "offerQtty01": 7_000,
    "buyForeignQtty": 400_000, "sellForeignQtty": 250_000, "room": "FPT",
}]}

SECURITY = {"content": [{
    "symbol": "FPT", "issuerName": "FPT Corporation", "tradePlace": "001", "parValue": 10_000,
    "securitiesInfo": {"symbol": "FPT", "status": "001", "listingQtty": 1_470_000_000,
                       "currentRoom": 0, "tradeLot": 100, "securedRatioMax": 50},
}]}


class _Response:
    def __init__(self, status: int, body=None):
        self.status_code = status
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("no body")
        return self._body


def _answers(**by_path):
    """A ``requests.get`` that serves each path's body, or the status it maps to."""
    def get(url, params=None, timeout=None, headers=None):
        for path, answer in by_path.items():
            if url.endswith(path):
                return answer if isinstance(answer, _Response) else _Response(200, answer)
        return _Response(404)
    return get


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(tcbs, "AUTH_FILE", tmp_path / "tcbs-auth.json")
    monkeypatch.setenv("TCBS_TOKEN", "jwt-test")
    monkeypatch.delenv("TCBS_BASE_URL", raising=False)
    config_module._config = copy.deepcopy(default_config.DEFAULT_CONFIG)
    set_config({"data_cache_dir": str(tmp_path / "cache")})
    yield
    config_module._config = copy.deepcopy(default_config.DEFAULT_CONFIG)


# --- symbols -------------------------------------------------------------------------

@pytest.mark.unit
@pytest.mark.parametrize("raw, expected", [
    ("FPT", ("FPT", "stock")),
    ("fpt.vn", ("FPT", "stock")),
    ("VCB.HM", ("VCB", "stock")),
    ("^VNINDEX", ("VNINDEX", "index")),
    ("VN30", ("VN30", "index")),
])
def test_vietnamese_symbols_are_read_as_tcbs_spells_them(raw, expected):
    assert tcbs.vn_symbol(raw) == expected


@pytest.mark.unit
@pytest.mark.parametrize("raw", ["0700.HK", "GC=F", "EURUSD=X", "BTC-USD", "BRK.B", ""])
def test_symbols_tcbs_cannot_hold_are_no_data_before_any_request(raw):
    with mock.patch.object(tcbs.requests, "get", side_effect=AssertionError("no request expected")), pytest.raises(NoMarketDataError):
        tcbs.vn_symbol(raw)
        with pytest.raises(NoMarketDataError):
            tcbs.get_stock_data(raw, "2026-01-01", TODAY)


# --- bars ------------------------------------------------------------------------------

@pytest.mark.unit
def test_stock_data_is_the_window_as_csv_with_todays_quote():
    with mock.patch.object(tcbs.requests, "get", _answers(**{
        tcbs.BARS_PATH: _bars(40), tcbs.QUOTES_PATH: QUOTE, tcbs.SECURITIES_PATH: SECURITY,
    })):
        start = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
        out = tcbs.get_stock_data("FPT.VN", start, TODAY)
    assert out.startswith("# Stock data for FPT (from FPT.VN)")
    assert "Date,Open,High,Low,Close,Volume" in out
    rows = [line for line in out.splitlines() if line[:4].isdigit() and line[4] == "-"]
    assert 6 <= len(rows) <= 9           # the weekdays of the last ten days, not all forty bars
    assert all(line[:10] >= start for line in rows)
    assert "# TCBS market snapshot for FPT" in out
    assert "Ceiling price: 107,000 VND" in out
    assert "Foreign buy / sell: 400,000 / 250,000 shares (net +150,000)" in out
    assert "Market cap: 149,205,000,000,000 VND" in out   # listed shares x last price
    assert "Exchange: HOSE" in out
    assert "Change: +1,500 VND (+1.50%)" in out


@pytest.mark.unit
def test_a_past_window_reads_no_bar_after_its_end_and_no_live_quote():
    end = datetime.now() - timedelta(days=30)
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: _bars(60)})):
        out = tcbs.get_stock_data("FPT", (end - timedelta(days=14)).strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
    rows = [line for line in out.splitlines() if line[:4].isdigit() and line[4] == "-"]
    assert rows and max(line[:10] for line in rows) <= end.strftime("%Y-%m-%d")
    assert "market snapshot" not in out


@pytest.mark.unit
def test_bars_are_cached_for_the_day_and_filtered_per_request():
    calls = []

    def get(url, params=None, timeout=None, headers=None):
        calls.append(url)
        return _Response(200, _bars(30))

    with mock.patch.object(tcbs.requests, "get", get):
        first = tcbs.load_ohlcv("FPT", TODAY)
        earlier = tcbs.load_ohlcv("FPT", (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d"))
    assert len(calls) == 1
    assert len(earlier) < len(first)
    assert list(first.columns[:6]) == ["Date", "Open", "High", "Low", "Close", "Volume"]


@pytest.mark.unit
def test_stale_bars_are_refused():
    old = datetime.now() - timedelta(days=400)
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: _bars(30, end=old)})), pytest.raises(NoMarketDataError, match="stale"):
        tcbs.load_ohlcv("FPT", TODAY)


@pytest.mark.unit
def test_an_empty_answer_is_no_data():
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: {"ticker": "XYZ", "data": []}})), pytest.raises(NoMarketDataError):
        tcbs.load_ohlcv("XYZ", TODAY)


@pytest.mark.unit
def test_indicators_compute_over_tcbs_bars():
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: _bars(80)})):
        out = tcbs.get_indicators("FPT.VN", "close_10_ema", TODAY, 5)
    assert out.startswith("## close_10_ema values from")
    assert f"{TODAY}:" in out
    assert "N/A" not in out.split(f"{TODAY}:")[1].splitlines()[0]


# --- failures the router reacts to -------------------------------------------------------

@pytest.mark.unit
def test_no_token_is_not_configured(monkeypatch):
    monkeypatch.delenv("TCBS_TOKEN")
    with pytest.raises(VendorNotConfiguredError, match="login tcbs"):
        tcbs.load_ohlcv("FPT", TODAY)


@pytest.mark.unit
def test_a_refused_token_is_not_configured():
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: _Response(401, {"message": "expired"})})), pytest.raises(VendorNotConfiguredError, match="expired"):
        tcbs.load_ohlcv("FPT", TODAY)


@pytest.mark.unit
@pytest.mark.parametrize("status", [429, 500, 503])
def test_throttles_and_outages_are_unavailable(status):
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: _Response(status)})), pytest.raises(VendorUnavailableError):
        tcbs.load_ohlcv("FPT", TODAY)


@pytest.mark.unit
def test_a_dropped_connection_is_unavailable():
    with mock.patch.object(tcbs.requests, "get", side_effect=tcbs.requests.ConnectionError("down")), pytest.raises(VendorUnavailableError):
        tcbs.load_ohlcv("FPT", TODAY)


@pytest.mark.unit
def test_the_token_goes_as_a_bearer_header_to_the_configured_host(monkeypatch):
    monkeypatch.setenv("TCBS_BASE_URL", "https://relay.example/")
    seen = {}

    def get(url, params=None, timeout=None, headers=None):
        seen.update(url=url, headers=headers, params=params)
        return _Response(200, _bars(30))

    with mock.patch.object(tcbs.requests, "get", get):
        tcbs.load_ohlcv("FPT", TODAY)
    assert seen["url"] == "https://relay.example" + tcbs.BARS_PATH
    assert seen["headers"]["Authorization"] == "Bearer jwt-test"
    assert seen["headers"]["Content-Type"] == "application/json"     # ananke refuses a GET without it
    assert seen["params"]["ticker"] == "FPT" and seen["params"]["type"] == "stock"


# --- fundamentals ------------------------------------------------------------------------

@pytest.mark.unit
def test_fundamentals_today_is_the_quote_and_listing():
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.QUOTES_PATH: QUOTE, tcbs.SECURITIES_PATH: SECURITY})):
        out = tcbs.get_fundamentals("FPT", TODAY)
    assert out.startswith("# Company Fundamentals for FPT")
    assert "Name: FPT Corporation" in out
    assert "Listed shares: 1,470,000,000 shares" in out
    assert "Foreign room remaining: 0 shares" in out


@pytest.mark.unit
def test_fundamentals_in_the_past_are_withheld_without_a_request():
    with mock.patch.object(tcbs.requests, "get", side_effect=AssertionError("no request expected")):
        out = tcbs.get_fundamentals("FPT", "2024-01-02")
    assert "withheld" in out


@pytest.mark.unit
def test_a_quote_nobody_has_is_no_data():
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.QUOTES_PATH: {"data": []}, tcbs.SECURITIES_PATH: {"content": []}})), pytest.raises(NoMarketDataError):
        tcbs.get_fundamentals("XYZ", TODAY)


# --- the sign-in -------------------------------------------------------------------------

@pytest.mark.unit
def test_sign_in_keeps_the_token_privately_and_sign_out_forgets_it(monkeypatch):
    monkeypatch.delenv("TCBS_TOKEN")

    def post(url, timeout=None, json=None):
        if url.endswith(tcbs.TOKEN_PATH):
            assert json == {"apiKey": "key-1", "otp": "123456"}
            return _Response(200, {"token": "jwt-new"})
        return _Response(200, {"expireDate": "2027-10-04T10:15:30+07:00"})

    with mock.patch.object(tcbs.requests, "post", post):
        record = tcbs.sign_in("key-1", "123456")
    assert record["api_key_expires"] == "2027-10-04T10:15:30+07:00"
    assert tcbs.token() == "jwt-new"
    assert stat.S_IMODE(tcbs.AUTH_FILE.stat().st_mode) == 0o600
    assert json.loads(tcbs.AUTH_FILE.read_text())["token"] == "jwt-new"
    assert tcbs.sign_out() is True
    assert tcbs.token() is None
    assert tcbs.sign_out() is False


@pytest.mark.unit
def test_a_refused_sign_in_says_why():
    with mock.patch.object(tcbs.requests, "post", lambda *a, **k: _Response(400, {"message": "OTP không hợp lệ"})), pytest.raises(VendorNotConfiguredError, match="OTP không hợp lệ"):
        tcbs.sign_in("key-1", "000000")
    with pytest.raises(VendorNotConfiguredError):
        tcbs.sign_in("", "123456")


@pytest.mark.unit
def test_the_env_token_wins_over_the_file(monkeypatch):
    tcbs._write_auth({"token": "jwt-file"})
    assert tcbs.token() == "jwt-test"
    monkeypatch.delenv("TCBS_TOKEN")
    assert tcbs.token() == "jwt-file"


@pytest.mark.unit
def test_the_newer_token_wins_between_own_file_and_vnstock(monkeypatch):
    """One login is enough: whichever side logged in last, its token wins."""
    monkeypatch.delenv("TCBS_TOKEN")
    # tradingagents signed in at t=1000, vnstock signed in later at t=2000
    tcbs._write_auth({"token": "jwt-old", "signed_in_at": 1000})
    monkeypatch.setattr(tcbs, "_vnstock_session", lambda: ("jwt-new", 2000))
    assert tcbs.token() == "jwt-new"
    # the newer token is synced back into the own file
    assert json.loads(tcbs.AUTH_FILE.read_text())["token"] == "jwt-new"

    # when own file is newer, it wins
    tcbs._write_auth({"token": "jwt-own", "signed_in_at": 3000})
    monkeypatch.setattr(tcbs, "_vnstock_session", lambda: ("jwt-vn", 2000))
    assert tcbs.token() == "jwt-own"

    # when vnstock has no token, own file is used
    tcbs._write_auth({"token": "jwt-only", "signed_in_at": 1000})
    monkeypatch.setattr(tcbs, "_vnstock_session", lambda: (None, 0))
    assert tcbs.token() == "jwt-only"


@pytest.mark.unit
def test_cli_login_and_logout_tcbs(monkeypatch):
    import cli.main as m

    monkeypatch.setattr(tcbs, "sign_in", lambda key, otp: {"token": "x", "api_key_expires": "2027-10-04"})
    monkeypatch.setattr(tcbs, "sign_out", lambda: True)
    runner = CliRunner()
    signed_in = runner.invoke(m.app, ["login", "tcbs"], input="key-1\n123456\n")
    assert signed_in.exit_code == 0, signed_in.output
    assert "Signed in to TCBS" in signed_in.output and "2027-10-04" in signed_in.output
    signed_out = runner.invoke(m.app, ["logout", "tcbs"])
    assert signed_out.exit_code == 0 and "Signed out of TCBS" in signed_out.output

    seen = {}
    monkeypatch.setenv("TCBS_API_KEY", "key-from-env")
    monkeypatch.setattr(tcbs, "sign_in", lambda key, otp: seen.update(key=key, otp=otp) or {"token": "x"})
    from_env = runner.invoke(m.app, ["login", "tcbs"], input="654321\n")
    assert from_env.exit_code == 0, from_env.output
    assert seen == {"key": "key-from-env", "otp": "654321"} and "TCBS_API_KEY" in from_env.output
    monkeypatch.delenv("TCBS_API_KEY")

    def refuse(key, otp):
        raise VendorNotConfiguredError("TCBS did not sign you in (bad otp).")

    monkeypatch.setattr(tcbs, "sign_in", refuse)
    refused = runner.invoke(m.app, ["login", "tcbs"], input="key-1\n000000\n")
    assert refused.exit_code == 1 and "bad otp" in refused.output


# --- in the chain --------------------------------------------------------------------------

@pytest.mark.unit
def test_tcbs_leads_the_default_price_chains_and_vn_is_benchmarked_to_vn30():
    vendors = default_config.DEFAULT_CONFIG["data_vendors"]
    assert vendors["core_stock_apis"].split(",")[0] == "tcbs"
    assert vendors["technical_indicators"].split(",")[0] == "tcbs"
    assert "tcbs" not in vendors["fundamental_data"]
    assert default_config.DEFAULT_CONFIG["benchmark_map"][".VN"] == "E1VFVN30.VN"
    for method in ("get_stock_data", "get_indicators", "get_fundamentals"):
        assert "tcbs" in router.VENDOR_METHODS[method]


@pytest.mark.unit
def test_a_us_symbol_passes_tcbs_to_yahoo_without_a_request():
    with mock.patch.object(tcbs.requests, "get", side_effect=AssertionError("no TCBS request expected")), \
         mock.patch.dict(router.VENDOR_METHODS["get_stock_data"], {"yfinance": lambda *a, **k: "yahoo rows"}):
        assert router.route_to_vendor("get_stock_data", "AAPL", "2026-01-01", TODAY) == "yahoo rows"


@pytest.mark.unit
def test_a_vn_symbol_is_served_by_tcbs_first():
    with mock.patch.object(tcbs.requests, "get", _answers(**{tcbs.BARS_PATH: _bars(40)})), \
         mock.patch.dict(router.VENDOR_METHODS["get_stock_data"], {"yfinance": lambda *a, **k: "yahoo rows"}):
        out = router.route_to_vendor("get_stock_data", "FPT.VN", "2026-01-01",
                                     (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"))
    assert out.startswith("# Stock data for FPT (from FPT.VN)")


@pytest.mark.unit
def test_signed_out_tcbs_falls_through_to_yahoo(monkeypatch):
    monkeypatch.delenv("TCBS_TOKEN")

    def vnstock_absent(symbol, *a, **k):
        raise VendorNotConfiguredError("vnstock is not installed")

    with mock.patch.dict(router.VENDOR_METHODS["get_stock_data"],
                         {"vnstock": vnstock_absent, "yfinance": lambda *a, **k: "yahoo rows"}):
        assert router.route_to_vendor("get_stock_data", "FPT.VN", "2026-01-01", TODAY) == "yahoo rows"


@pytest.mark.unit
def test_a_frame_from_tcbs_bars_keeps_the_hanoi_date():
    body = {"data": [{"open": 1, "high": 1, "low": 1, "close": 1, "volume": 1,
                      "tradingDate": "2026-10-23T17:00:00.000Z"}]}   # midnight Oct 24 in Hanoi
    frame = tcbs._bars_frame(body)
    assert frame.loc[0, "Date"] == pd.Timestamp("2026-10-24")


# --- listing a basket ---------------------------------------------------------------

BASKET = {"tradingDate": "24/10/2026", "data": [
    {"symbol": "VNM", "matchPrice": 60_000, "changePercent": -0.5, "totalVol": 1_000, "ceilPrice": 64_000,
     "floorPrice": 56_000, "refPrice": 60_300},
    {"symbol": "FPT", "matchPrice": 101_500, "changePercent": 1.5, "totalVol": 3_200_000, "ceilPrice": 107_000,
     "floorPrice": 93_000, "refPrice": 100_000},
]}


@pytest.mark.unit
def test_a_basket_lists_its_symbols_with_the_days_quote():
    seen = {}

    def get(url, params=None, timeout=None, headers=None):
        seen.update(params)
        return _Response(200, BASKET)

    with mock.patch.object(tcbs.requests, "get", get):
        rows = tcbs.list_symbols("vn30")
    assert seen == {"index": 2}
    assert [r["symbol"] for r in rows] == ["FPT", "VNM"]
    assert rows[0]["price"] == 101_500 and rows[0]["change_percent"] == 1.5
    with pytest.raises(ValueError, match="Unknown basket"):
        tcbs.list_symbols("NASDAQ")


@pytest.mark.unit
def test_cli_tickers_prints_a_table_or_plain_symbols(monkeypatch):
    import cli.main as m

    monkeypatch.setattr(tcbs, "list_symbols", lambda basket: [
        {"symbol": "FPT", "price": 101_500.0, "change_percent": 1.5, "volume": 3_200_000.0,
         "ceiling": 107_000.0, "floor": 93_000.0, "reference": 100_000.0}])
    runner = CliRunner()
    table = runner.invoke(m.app, ["tickers", "VN30"])
    assert table.exit_code == 0, table.output
    assert "FPT.VN" in table.output and "101,500" in table.output
    plain = runner.invoke(m.app, ["tickers", "VN30", "--plain"])
    assert plain.output.strip() == "FPT.VN"

    def refuse(basket):
        raise VendorNotConfiguredError(tcbs.LOGIN_HINT)

    monkeypatch.setattr(tcbs, "list_symbols", refuse)
    assert runner.invoke(m.app, ["tickers"]).exit_code == 1


# --- the person's book -----------------------------------------------------------------

def _jwt(**claims):
    import base64

    def part(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part({'custodyID': '105C000001', 'exp': 1800000000, **claims})}.sig"


PROFILE = {"basicInfo": {"custodyCode": "105C000001", "fullName": "A", "status": "ACTIVE"}, "bankSubAccounts": [
    {"accountNo": "0001N1", "accountName": "Thường", "accountType": "NORMAL", "status": "ACTIVE", "isDefault": "Y"},
    {"accountNo": "0001M1", "accountName": "Ký quỹ", "accountType": "MARGIN", "status": "ACTIVE", "isDefault": "N"},
    {"accountNo": "105C0001D", "accountName": "Phái sinh", "accountType": "DERIVATIVE", "status": "ACTIVE", "isDefault": "N"},
]}
def _row(symbol, total, cost, price, sec_type="001", available=None, t0=0, mortgaged=0):
    """A holdings row as TCBS answers it (the documentation's ``assets`` shape differs)."""
    return {"symbol": symbol, "secType": sec_type, "totalQtty": total,
            "availableTrading": total - t0 - mortgaged if available is None else available,
            "t0": t0, "t1": 0, "t2": 0, "blocked": 0, "mortgaged": mortgaged,
            "costPrice": cost, "currentPrice": price}


HOLDINGS = {
    "0001N1": {"stock": [_row("FPT", 500, 60_000, 70_000), _row("HPG", 1000, 25_000, 21_000, t0=200),
                         _row("NPM123021", 3310, 105_000, 100_000, sec_type="012")]},       # a bond
    "0001M1": {"stock": [_row("fpt", 500, 80_000, 70_000, mortgaged=500), _row("VNM", 0, 60_000, 60_000)]},
}
CASH = {"0001N1": {"data": [{"cashBalance": 10_000_000, "accountNo": "0001N1"}]},
        "0001M1": {"data": [{"cashBalance": 2_500_000, "accountNo": "0001M1"}]}}


def _account_api(profile=PROFILE, holdings=HOLDINGS, cash=CASH):
    def get(url, params=None, timeout=None, headers=None):
        if "/get-profile/by-username/105C000001" in url:
            return _Response(200, profile)
        for account in ("0001N1", "0001M1", "105C0001D"):
            if url.endswith(f"/accounts/{account}/se"):
                return _Response(200, holdings[account]) if account in holdings else _Response(500)
            if url.endswith(f"/accounts/{account}/cashInvestments"):
                return _Response(200, cash[account]) if account in cash else _Response(500)
        return _Response(404)
    return get


@pytest.fixture
def signed_in_account(monkeypatch):
    monkeypatch.setenv("TCBS_TOKEN", _jwt())
    monkeypatch.delenv("TCBS_ACCOUNT_NO", raising=False)
    monkeypatch.delenv("TCBS_CUSTODY_CODE", raising=False)


@pytest.mark.unit
def test_the_custody_account_is_read_from_the_token(signed_in_account, monkeypatch):
    assert tcbs.custody_code() == "105C000001"
    assert tcbs.token_claims()["exp"] == 1800000000
    monkeypatch.setenv("TCBS_TOKEN", "not-a-jwt")
    with pytest.raises(VendorNotConfiguredError, match="TCBS_CUSTODY_CODE"):
        tcbs.custody_code()
    monkeypatch.setenv("TCBS_CUSTODY_CODE", "105C999999")
    assert tcbs.custody_code() == "105C999999"


@pytest.mark.unit
def test_the_documented_assets_shape_is_read_too(signed_in_account):
    api = _account_api(holdings={"0001N1": {"assets": [{"symbol": "VCB", "quantity": 10, "avgPrice": 90_000,
                                                          "marketValue": 950_000}]}, "0001M1": {"stock": []}})
    with mock.patch.object(tcbs.requests, "get", api):
        rows = tcbs.holdings("0001N1")
    assert rows == [{"symbol": "VCB", "secType": "001", "stock": True, "quantity": 10, "available": None,
                     "settling": 0, "mortgaged": 0, "avgPrice": 90_000, "currentPrice": None, "marketValue": 950_000}]


@pytest.mark.unit
def test_only_the_stock_sub_accounts_are_read(signed_in_account):
    with mock.patch.object(tcbs.requests, "get", _account_api()):
        accounts = tcbs.sub_accounts()
    assert [a["accountNo"] for a in accounts] == ["0001N1", "0001M1"]       # the derivative account is not stock


@pytest.mark.unit
def test_the_book_sums_positions_across_sub_accounts_with_a_weighted_average(signed_in_account):
    with mock.patch.object(tcbs.requests, "get", _account_api()):
        book = tcbs.portfolio()
    assert book.currency == "VND" and book.cash == 12_500_000
    fpt = book.position_in("FPT.VN")
    assert fpt.quantity == 1000 and fpt.average_price == 70_000      # 500 at 60k and 500 at 80k
    assert book.position_in("HPG").quantity == 1000
    assert book.position_in("VNM") is None                           # a zero quantity is not a position
    assert "Current position in FPT.VN: 1,000 units, average price 70,000.00" in book.render("FPT.VN")
    assert "Cash available: 12,500,000.00 VND" in book.render("FPT.VN")


@pytest.mark.unit
def test_a_sub_account_that_cannot_be_read_blocks_the_run_s_book_but_not_the_listing(signed_in_account):
    api = _account_api(holdings={"0001N1": HOLDINGS["0001N1"]})
    with mock.patch.object(tcbs.requests, "get", api):
        data = tcbs.book()
        assert data["accounts"][0]["error"] is None and data["accounts"][1]["error"]
        with pytest.raises(VendorUnavailableError, match="0001M1"):
            tcbs.portfolio()


@pytest.mark.unit
def test_every_sub_account_missing_at_once_reads_as_tcbs_overnight_processing(signed_in_account, monkeypatch):
    monkeypatch.setattr(tcbs, "book", lambda: {"accounts": [
        {"accountNo": n, "holdings": [], "cash": None,
         "error": f"TCBS answered Se info not found for /aion/v1/accounts/{n}/se"} for n in ("0001N1", "0001M1")]})
    with pytest.raises(VendorUnavailableError, match="overnight; try again in the morning"):
        tcbs.portfolio()


@pytest.mark.unit
def test_named_sub_accounts_skip_the_profile(signed_in_account, monkeypatch):
    monkeypatch.setenv("TCBS_ACCOUNT_NO", "0001N1")
    with mock.patch.object(tcbs.requests, "get", _account_api(profile=None)):
        book = tcbs.portfolio()
    assert [p.ticker for p in book.positions] == ["FPT", "HPG"] and book.cash == 10_000_000


@pytest.mark.unit
def test_cli_portfolio_shows_the_book_and_whether_a_ticker_is_held(signed_in_account, monkeypatch):
    import cli.main as m

    runner = CliRunner()
    with mock.patch.object(tcbs.requests, "get", _account_api()):
        result = runner.invoke(m.app, ["portfolio", "--ticker", "FPT.VN"])
    assert result.exit_code == 0, result.output
    assert "NORMAL 0001N1" in result.output and "MARGIN 0001M1" in result.output
    assert "35,000,000" in result.output and "Cash: 10,000,000 VND" in result.output
    assert "200 settling" in result.output and "500 pledged" in result.output
    assert "NPM123021" in result.output and "not a stock" in result.output
    assert "FPT.VN: held, 1,000 shares at 70,000 VND average" in result.output
    assert "TCBS sign-in valid until 2027-01-15" in result.output

    monkeypatch.delenv("TCBS_TOKEN")
    assert runner.invoke(m.app, ["portfolio"]).exit_code == 1


@pytest.mark.unit
def test_a_run_can_take_its_book_from_tcbs(signed_in_account, monkeypatch):
    import cli.main as m

    with mock.patch.object(tcbs.requests, "get", _account_api()):
        book = m._load_book("tcbs")
    assert book.position_in("fpt").quantity == 1000


@pytest.mark.unit
def test_a_book_already_read_gives_the_summed_portfolio():
    data = {"accounts": [
        {"accountNo": "1", "error": None, "cash": 400_000.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 400.0, "avgPrice": 23_000.0},
            {"symbol": "BOND1", "stock": False, "quantity": 5.0, "avgPrice": 100_000.0}]},
        {"accountNo": "2", "error": None, "cash": 3_969.0, "holdings": [
            {"symbol": "TCB", "stock": True, "quantity": 33.0, "avgPrice": 21_800.0}]}],
        "derivatives": {"positions": [{"symbol": "VN30F2612", "net": -2, "avgPrice": 1_300.0}]}}
    book = tcbs.portfolio_from_book(data)
    tcb, future = book.positions
    assert tcb.ticker == "TCB" and tcb.quantity == 433
    assert tcb.average_price == pytest.approx((400 * 23_000 + 33 * 21_800) / 433)
    assert book.cash == 403_969
    assert future.ticker == "VN30F2612" and future.quantity == -2 and future.average_price == 1_300.0


@pytest.mark.unit
def test_a_partial_book_is_refused():
    data = {"accounts": [{"accountNo": "1", "error": "timeout", "cash": None, "holdings": []}], "derivatives": {}}
    with pytest.raises(VendorUnavailableError, match="could not serve the whole book"):
        tcbs.portfolio_from_book(data)


# --- stored_api_key ------------------------------------------------------------------


@pytest.mark.unit
def test_stored_api_key_from_auth_file(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "t", "api_key": "ak123", "signed_in_at": 1}')
    monkeypatch.setattr(tcbs, "AUTH_FILE", auth)
    assert tcbs.stored_api_key() == "ak123"


@pytest.mark.unit
def test_stored_api_key_missing(tmp_path, monkeypatch):
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "t", "signed_in_at": 1}')
    monkeypatch.setattr(tcbs, "AUTH_FILE", auth)
    assert tcbs.stored_api_key() is None


@pytest.mark.unit
def test_sign_in_saves_api_key(tmp_path, monkeypatch):
    auth = tmp_path / "sign-in-auth.json"
    monkeypatch.setattr(tcbs, "AUTH_FILE", auth)
    fake_resp = type("R", (), {"status_code": 200, "json": lambda self: {"token": "jwt123"}})()
    monkeypatch.setattr("requests.post", lambda *a, **kw: fake_resp)
    monkeypatch.setattr(tcbs, "_share_to_vnstock", lambda *a: None)
    monkeypatch.setattr(tcbs, "api_key_expiry", lambda ak: None)
    tcbs.sign_in("my_api_key", "123456")
    saved = json.loads(auth.read_text())
    assert saved["api_key"] == "my_api_key"
    assert saved["token"] == "jwt123"
