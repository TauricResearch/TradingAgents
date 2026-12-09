"""Unit tests for the Tradex Agent Web Dashboard."""

import io
import json
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from threading import Event
from types import SimpleNamespace

import pytest

from cli import web_app
from cli.web_app import GLOBAL_STATE, WebDashboardHandler


class DummyRequest:
    def __init__(self, method: str, path: str, body: bytes = b"") -> None:
        self.method = method
        self.path = path
        self.body = body

    def makefile(self, *args, **kwargs):
        return io.BytesIO(self.body)


class DummyHandler(WebDashboardHandler):
    """Subclass of WebDashboardHandler for testing without live TCP sockets."""

    def __init__(self, method: str, path: str, body: bytes = b"") -> None:
        self.requestline = f"{method} {path} HTTP/1.1"
        self.command = method
        self.path = path
        self.request_version = "HTTP/1.1"
        self.headers = {"Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.response_status = None
        self.response_headers = {}

    def send_response(self, code, message=None):
        self.response_status = code

    def send_header(self, keyword, value):
        self.response_headers[keyword] = value

    def end_headers(self):
        pass


@pytest.fixture
def analysis_state(monkeypatch):
    state = web_app.AnalysisState()
    monkeypatch.setattr(web_app, "GLOBAL_STATE", state)
    return state


def test_dashboard_reserves_slot_before_starting_worker(monkeypatch, analysis_state):
    starting = Event()
    release = Event()

    class DelayedWorker:
        def __init__(self, **kwargs):
            pass

        def start(self):
            if not starting.is_set():
                starting.set()
                assert release.wait(timeout=5)

    monkeypatch.setattr(web_app, "threading", SimpleNamespace(Thread=DelayedWorker))
    first = DummyHandler("POST", "/api/run", b'{"ticker":"INFY"}')
    second = DummyHandler("POST", "/api/ipo/analyze", b'{"symbol":"EXAMPLE"}')
    # Use a real request thread and hold worker startup open without running the graph.
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(first.do_POST)
        try:
            assert starting.wait(timeout=5)
            second.do_POST()
        finally:
            release.set()
        pending.result(timeout=5)

    assert first.response_status == HTTPStatus.OK
    assert second.response_status == HTTPStatus.CONFLICT


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/run", b"{"),
        ("/api/run", b"[]"),
        ("/api/run", b'{"ticker":42}'),
        ("/api/run", b'{"ticker":"INFY","depth":false}'),
        ("/api/run", b'{"ticker":"INFY","date":"2026-02-30"}'),
        ("/api/ipo/analyze", b"{}"),
    ],
)
def test_dashboard_rejects_invalid_analysis(monkeypatch, analysis_state, path, body):
    def unexpected_worker(**kwargs):
        pytest.fail("Invalid input started a worker")

    monkeypatch.setattr(web_app.threading, "Thread", unexpected_worker)
    handler = DummyHandler("POST", path, body)
    handler.do_POST()
    assert handler.response_status == HTTPStatus.BAD_REQUEST
    assert json.loads(handler.wfile.getvalue())["error"]
    assert analysis_state.status == "idle"


def test_dashboard_releases_slot_after_thread_start_failure(monkeypatch, analysis_state):
    class Worker:
        attempts = 0

        def __init__(self, **kwargs):
            self.__class__.attempts += 1

        def start(self):
            if self.attempts == 1:
                raise RuntimeError("cannot start thread")

    monkeypatch.setattr(web_app.threading, "Thread", Worker)
    handler = DummyHandler("POST", "/api/run", b'{"ticker":"INFY"}')
    handler.do_POST()
    assert handler.response_status == HTTPStatus.INTERNAL_SERVER_ERROR
    assert analysis_state.status == "idle"

    retry = DummyHandler("POST", "/api/ipo/analyze", b'{"symbol":"EXAMPLE"}')
    retry.do_POST()
    assert retry.response_status == HTTPStatus.OK


def test_dashboard_reports_worker_setup_failure(monkeypatch, analysis_state):
    from cli import prompts

    def fail_detection(ticker):
        raise RuntimeError("asset detection failed")

    class InlineWorker:
        def __init__(self, *, target, args, daemon):
            self.target = target
            self.args = args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(prompts, "detect_asset_type", fail_detection)
    monkeypatch.setattr(web_app.threading, "Thread", InlineWorker)
    handler = DummyHandler("POST", "/api/run", b'{"ticker":"INFY"}')
    handler.do_POST()
    assert handler.response_status == HTTPStatus.OK
    assert analysis_state.status == "error"
    assert analysis_state.error_message == "asset detection failed"


@pytest.mark.unit
def test_web_state_snapshot():
    GLOBAL_STATE.reset()
    assert GLOBAL_STATE.status == "idle"

    GLOBAL_STATE.add_message("System", "Testing message", "system")
    snapshot = GLOBAL_STATE.get_snapshot()

    assert snapshot["status"] == "idle"
    assert snapshot["total_messages"] == 1
    assert snapshot["new_messages"][0]["sender"] == "System"
    assert snapshot["new_messages"][0]["content"] == "Testing message"


@pytest.mark.unit
def test_dashboard_get_index():
    handler = DummyHandler("GET", "/")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    body = handler.wfile.getvalue().decode("utf-8")
    assert "Tradex Agent" in body
    assert "Analysis Parameters" in body
    assert 'id="market-select"' in body
    assert '<option value="india">India</option>' in body
    assert '<option value="global">Global</option>' in body
    assert "Google Colab" in body
    assert "Local Ollama" in body
    assert "Live Active & Upcoming Indian IPOs (Auto-Discovered)" in body
    assert 'id="ipo-dropdown-select"' in body
    assert "optgroup" in body
    assert "loadIPODirectory" in body
    assert "Search IPO Company or DRHP Symbol" not in body


@pytest.mark.parametrize(
    ("body", "ticker", "asset_type"),
    [
        ({"ticker": "RELIANCE", "market": "india", "asset_type": "stock"}, "RELIANCE.NS", "stock"),
        ({"ticker": "500325.BO", "market": "india", "asset_type": "stock"}, "500325.BO", "stock"),
        ({"ticker": "QQQ", "market": "global"}, "QQQ", "stock"),
        ({"ticker": "0700.HK", "market": "global"}, "0700.HK", "stock"),
        ({"ticker": "MON100.NS", "market": "india", "asset_type": "etf"}, "MON100.NS", "etf"),
        ({"ticker": "AAPL", "asset_type": "stock"}, "AAPL", "stock"),
    ],
)
def test_dashboard_market_analysis_request(body, ticker, asset_type):
    request = web_app._validate_analysis_request(body, ipo=False)
    assert request["ticker"] == ticker
    assert request["asset_type"] == asset_type


@pytest.mark.parametrize(
    "market, asset_type", [("global", "etf"), ("global", "ipo"), ("other", "stock")]
)
def test_dashboard_rejects_unavailable_market_modes(market, asset_type):
    handler = DummyHandler(
        "POST",
        "/api/run",
        json.dumps({"ticker": "SPY", "market": market, "asset_type": asset_type}).encode(),
    )
    handler.do_POST()
    assert handler.response_status == HTTPStatus.BAD_REQUEST


@pytest.mark.unit
def test_dashboard_get_status():
    GLOBAL_STATE.reset()
    handler = DummyHandler("GET", "/api/status?offset=0")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    data = json.loads(handler.wfile.getvalue().decode("utf-8"))
    assert data["status"] == "idle"
    assert "agent_statuses" in data


def test_dashboard_equity_quote_keeps_bse_identity(monkeypatch):
    def get_quote(ticker):
        assert ticker == "500325.BO"
        return {"symbol": ticker, "exchange": "BSE", "price": None, "status": "missing"}

    monkeypatch.setattr(web_app, "equity_quote", get_quote)
    handler = DummyHandler("GET", "/api/equity/quote?ticker=500325.BO")
    handler.do_GET()
    assert handler.response_status == HTTPStatus.OK
    assert json.loads(handler.wfile.getvalue())["price"] is None


@pytest.mark.unit
def test_dashboard_live_file_logging(tmp_path):
    log_file = tmp_path / "test_run.log"
    GLOBAL_STATE.reset()
    GLOBAL_STATE.log_file_path = log_file

    GLOBAL_STATE.add_message("MARKET", "Analyzing technical indicators...", "tool")
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "[MARKET]" in content
    assert "Analyzing technical indicators..." in content

    handler = DummyHandler("GET", "/api/log")
    handler.do_GET()
    assert handler.response_status == HTTPStatus.OK
    assert b"Analyzing technical indicators..." in handler.wfile.getvalue()


@pytest.mark.unit
def test_dashboard_get_config(monkeypatch):
    monkeypatch.setenv("COLAB_LLM_URL", "https://facts-test.trycloudflare.com")
    monkeypatch.setenv("LOCAL_LLM_URL", "http://localhost:11434/v1")

    handler = DummyHandler("GET", "/api/config")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    data = json.loads(handler.wfile.getvalue().decode("utf-8"))
    assert data["colab_url"] == "https://facts-test.trycloudflare.com"
    assert data["local_url"] == "http://localhost:11434/v1"


@pytest.mark.unit
def test_dashboard_download_html_report():
    GLOBAL_STATE.reset()
    GLOBAL_STATE.ticker = "VEDPOWER"
    GLOBAL_STATE.trade_date = "2026-10-31"
    GLOBAL_STATE.report_html = "<html><body><h1>Report</h1></body></html>"

    handler = DummyHandler("GET", "/api/report/download?format=html")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    assert (
        'attachment; filename="TradingAgents_Report_VEDPOWER_2026-10-31.html"'
        in handler.response_headers.get("Content-Disposition", "")
    )
    assert handler.response_headers.get("Content-Type") == "text/html; charset=utf-8"
    assert b"<h1>Report</h1>" in handler.wfile.getvalue()


@pytest.mark.unit
def test_dashboard_download_md_report():
    GLOBAL_STATE.reset()
    GLOBAL_STATE.ticker = "VEDPOWER"
    GLOBAL_STATE.trade_date = "2026-10-31"
    GLOBAL_STATE.report_md = "# VEDPOWER Report"

    handler = DummyHandler("GET", "/api/report/download?format=md")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    assert (
        'attachment; filename="TradingAgents_Report_VEDPOWER_2026-10-31.md"'
        in handler.response_headers.get("Content-Disposition", "")
    )
    assert handler.response_headers.get("Content-Type") == "text/markdown; charset=utf-8"
    assert b"# VEDPOWER Report" in handler.wfile.getvalue()


@pytest.mark.unit
def test_dashboard_reports_list():
    handler = DummyHandler("GET", "/api/reports/list")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    data = json.loads(handler.wfile.getvalue().decode("utf-8"))
    assert isinstance(data, list)


@pytest.mark.unit
def test_dashboard_etf_details(monkeypatch):
    import tradingagents.dataflows.vendors.etf_vendor as etf_mod

    mock_details = {
        "ticker": "NIFTYBEES",
        "canonical_symbol": "NIFTYBEES.NS",
        "name": "Nippon India ETF Nifty 50 BeES",
        "current_price": 262.89,
        "52_week_high": 302.25,
        "52_week_low": 251.7,
        "volume": 5671007,
        "average_volume": 6590948,
        "underlying_benchmark": "Nifty 50 Index",
        "asset_class": "Large Cap Equity",
        "exchange": "NSE / BSE India",
    }
    monkeypatch.setattr(etf_mod, "get_etf_details", lambda ticker: mock_details)

    handler = DummyHandler("GET", "/api/etf/details?ticker=NIFTYBEES")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    data = json.loads(handler.wfile.getvalue().decode("utf-8"))
    assert data["ticker"] == "NIFTYBEES"
    assert "current_price" in data
    assert "underlying_benchmark" in data


@pytest.mark.unit
def test_dashboard_mf_details(monkeypatch):
    import tradingagents.dataflows.vendors.amfi_mf as mf_mod

    mock_details = {
        "meta": {"scheme_name": "Parag Parikh Flexi Cap Fund", "fund_house": "PPFAS Mutual Fund"},
        "current_nav": "82.50",
        "returns": {"1M": 1.5, "1Y": 24.2, "3Y": 19.8, "5Y": 22.1},
    }
    monkeypatch.setattr(mf_mod, "get_mutual_fund_details", lambda code: mock_details)

    handler = DummyHandler("GET", "/api/mf/details?code=122639")
    handler.do_GET()

    assert handler.response_status == HTTPStatus.OK
    data = json.loads(handler.wfile.getvalue().decode("utf-8"))
    assert data["meta"]["scheme_name"] == "Parag Parikh Flexi Cap Fund"
    assert data["current_nav"] == "82.50"
    assert data["returns"]["1Y"] == 24.2


@pytest.mark.unit
def test_dashboard_portfolio_analyze_and_download(monkeypatch):
    from tradingagents.analysis import portfolio_analyzer

    monkeypatch.setattr(portfolio_analyzer, "get_fundamentals_dict", lambda ticker: {})
    monkeypatch.setattr(portfolio_analyzer, "fetch_indian_news", lambda *args, **kwargs: [])
    payload = json.dumps(
        {
            "holdings": [{"ticker": "RELIANCE.NS", "quantity": 10, "buy_price": 2800.0}],
            "cash": 15000.0,
        }
    ).encode("utf-8")

    handler = DummyHandler("POST", "/api/portfolio/analyze", body=payload)
    handler.do_POST()

    assert handler.response_status == HTTPStatus.OK
    data = json.loads(handler.wfile.getvalue().decode("utf-8"))
    assert "summary" in data
    assert "holdings" in data
    assert "html_report" in data
    assert data["summary"]["holdings_count"] == 1
    assert data["summary"]["cost_basis_estimates"] == 1
    assert data["holdings"][0]["price_observation"]["status"] == "missing"
    assert data["holdings"][0]["current_price"] == 2800.0

    # Verify download of portfolio HTML
    dl_handler = DummyHandler("GET", "/api/portfolio/download")
    dl_handler.do_GET()

    assert dl_handler.response_status == HTTPStatus.OK
    assert "TradingAgents_Portfolio_Report_" in dl_handler.response_headers.get(
        "Content-Disposition", ""
    )
    assert b"Portfolio Health" in dl_handler.wfile.getvalue()
    assert b"purchase price used" in dl_handler.wfile.getvalue()


@pytest.mark.unit
def test_dashboard_ipo_directory_and_details(monkeypatch):
    import tradingagents.dataflows.vendors.ipo_vendor as ipo_mod

    mock_ipos = [
        {
            "symbol": "BOMBAYCOATED",
            "name": "Bombay Coated and Special Steels Limited",
            "status": "Open",
            "gmp": 18.0,
        },
        {
            "symbol": "BLSPOLYMERS",
            "name": "BLS Polymers Limited",
            "status": "Upcoming",
            "gmp": 25.0,
        },
        {"symbol": "SWIGGY", "name": "Swiggy Limited", "status": "Listed", "gmp": 0.0},
    ]

    mock_details_map = {
        "SWIGGY": {
            "symbol": "SWIGGY",
            "name": "Swiggy Limited",
            "is_listed": True,
            "action_verdict": "ALREADY LISTED — SWITCH TO STOCK ANALYSIS",
            "cmp": 420.50,
            "fresh_pct": 39.7,
            "ofs_pct": 60.3,
            "promoter_exit_flag": True,
            "objects_of_issue": [
                {"title": "Corporate Development", "amount_cr": 1500.0, "desc": "Expansion"}
            ],
            "qoq_financials": [{"metric": "Revenue", "q1_fy25": "1200 Cr"}],
            "peers": [{"company": "Zomato", "pe": "85.0x"}],
        },
        "BOMBAYCOATED": {
            "symbol": "BOMBAYCOATED",
            "name": "Bombay Coated and Special Steels Limited",
            "is_listed": False,
            "cut_off_price": 82.0,
            "lot_size": 182,
            "issue_size_cr": 183.06,
            "fresh_issue_cr": 183.06,
            "ofs_cr": 0.0,
            "fresh_pct": 100.0,
            "action_verdict": "FLIP ONLY",
            "objects_of_issue": [
                {"title": "Repayment of borrowings", "amount_cr": 125.0, "desc": "Debt repayment"}
            ],
            "qoq_financials": [],
            "peers": [{"company": "BMW Industries", "pe": "14.98x"}],
        },
    }

    monkeypatch.setattr(ipo_mod, "get_active_ipos", lambda: mock_ipos)
    monkeypatch.setattr(
        ipo_mod,
        "get_ipo_details",
        lambda sym: mock_details_map.get(
            sym, {"symbol": sym, "found": False, "is_listed": False, "error": "Not found"}
        ),
    )

    # 1. Test /api/ipo/directory
    dir_handler = DummyHandler("GET", "/api/ipo/directory")
    dir_handler.do_GET()

    assert dir_handler.response_status == HTTPStatus.OK
    ipos = json.loads(dir_handler.wfile.getvalue().decode("utf-8"))
    assert isinstance(ipos, list)
    assert len(ipos) == 3
    symbols = [x.get("symbol") for x in ipos]
    assert "BOMBAYCOATED" in symbols
    assert "SWIGGY" in symbols
    assert "BLSPOLYMERS" in symbols

    # 2. Test /api/ipo/details for already listed stock (Swiggy)
    det_handler = DummyHandler("GET", "/api/ipo/details?symbol=SWIGGY")
    det_handler.do_GET()

    assert det_handler.response_status == HTTPStatus.OK
    data = json.loads(det_handler.wfile.getvalue().decode("utf-8"))
    assert data["symbol"] == "SWIGGY"
    assert data["name"] == "Swiggy Limited"
    assert data["is_listed"] is True
    assert data["action_verdict"] == "ALREADY LISTED — SWITCH TO STOCK ANALYSIS"
    assert data["fresh_pct"] == 39.7
    assert data["ofs_pct"] == 60.3
    assert data["promoter_exit_flag"] is True

    # 3. Test /api/ipo/details for unlisted IPO (Bombay Coated)
    bc_handler = DummyHandler("GET", "/api/ipo/details?symbol=BOMBAYCOATED")
    bc_handler.do_GET()
    assert bc_handler.response_status == HTTPStatus.OK
    bc_data = json.loads(bc_handler.wfile.getvalue().decode("utf-8"))
    assert bc_data["name"] == "Bombay Coated and Special Steels Limited"
    assert bc_data["is_listed"] is False
    assert bc_data["cut_off_price"] == 82.0
    assert bc_data["lot_size"] == 182
    assert bc_data["issue_size_cr"] == 183.06
    assert bc_data["fresh_pct"] == 100.0
    assert bc_data["action_verdict"] == "FLIP ONLY"
