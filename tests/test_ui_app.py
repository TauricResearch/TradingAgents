"""The UI's web server: read-only routes, server-sent events after each scan, bound to this machine."""

import asyncio
import inspect
import socket
import threading
import webbrowser

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from cli import main as cli  # noqa: E402
from tradingagents.ui import app as ui_app  # noqa: E402


@pytest.fixture
def client(tmp_path):
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.unit
def test_every_route_only_reads(client):
    routes = [r for r in client.app.routes if isinstance(r, APIRoute)]
    view_routes = {r.path for r in routes if r.methods <= {"GET", "HEAD"}}
    assert {"/api/overview", "/api/account", "/api/account/whatif", "/api/status",
            "/api/events", "/api/chart/{symbol}", "/api/replay", "/api/run"} <= view_routes
    assert client.post("/api/overview").status_code == 405


@pytest.mark.unit
def test_the_screens_answer_with_empty_records(client):
    body = client.get("/api/overview").json()
    assert body["indices"] == {} and body["scan"] == {"running": False}
    assert client.get("/api/account").json()["rows"] == []
    assert client.get("/api/status").json()["docgraph"]["configured"] is False


@pytest.mark.unit
def test_what_if_reads_its_moves_and_refuses_the_rest(client):
    assert ui_app.parse_moves({"all": "-5", "pct.tcb": "2", "price.HDB": "21000"}) == {
        "all_pct": -5.0, "pct": {"TCB": 2.0}, "price": {"HDB": 21000.0}}
    assert client.get("/api/account/whatif?price.TCB=21000").status_code == 200
    assert client.get("/api/account/whatif?foo=1").status_code == 400
    assert client.get("/api/account/whatif?pct.TCB=abc").status_code == 400
    for bad in ("all=nan", "all=inf", "price.TCB=0", "price.TCB=-5", "pct.TCB=-100", "all=-100"):
        assert client.get("/api/account/whatif?" + bad).status_code == 400, bad


@pytest.mark.unit
def test_a_foreign_host_header_is_refused(client):
    assert client.get("/api/account").status_code == 200
    assert client.get("/api/account", headers={"Host": "evil.example"}).status_code == 400


@pytest.mark.unit
def test_the_stream_sends_the_overview_after_each_scan_and_keeps_alive():
    versions = iter([0, 0, 1, 1, 1, 1])
    current = {"v": 0}

    def version():
        current["v"] = next(versions, current["v"])
        return current["v"]

    ticks = {"n": 0}

    async def disconnected():
        ticks["n"] += 1
        return ticks["n"] > 4

    async def no_wait(_s):
        return None

    async def collect():
        return [chunk async for chunk in ui_app.sse_stream(version, lambda: {"day": "2026-11-09"}, disconnected,
                                                           sleep=no_wait, poll_s=1.0, keepalive_s=2.0)]

    chunks = asyncio.run(collect())
    assert chunks == ['event: overview\ndata: {"day": "2026-11-09"}\n\n', ": keepalive\n\n"]


@pytest.mark.unit
def test_a_payload_json_cannot_hold_is_skipped_not_fatal():
    versions = iter([0, 1, 2])
    builds = iter([{"x": float("nan")}, {"x": 1}])

    answers = iter([False, False, True])

    async def disconnected():
        return next(answers)

    async def no_wait(_s):
        return None

    async def collect():
        return [c async for c in ui_app.sse_stream(lambda: next(versions, 2), lambda: next(builds), disconnected,
                                                   sleep=no_wait, poll_s=1.0, keepalive_s=99.0)]

    assert asyncio.run(collect()) == ['event: overview\ndata: {"x": 1}\n\n']


@pytest.mark.unit
def test_the_server_only_listens_on_this_machine():
    assert ui_app.HOST == "127.0.0.1"
    assert "host" not in inspect.signature(cli.ui).parameters


@pytest.mark.unit
def test_the_build_is_served_without_shadowing_the_api(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>ui</html>")
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    client = TestClient(ui_app.create_app(config, "VN30", loop=None, dist=dist), base_url="http://127.0.0.1")
    status = client.get("/api/status")
    assert status.headers["content-type"].startswith("application/json")
    assert status.json()["docgraph"]["configured"] is False
    page = client.get("/")
    assert page.status_code == 200 and "<html>ui</html>" in page.text


@pytest.fixture
def ui_run(monkeypatch, tmp_path):
    """``cli.ui`` with the server, the loop and the port check faked; returns what they saw."""
    import uvicorn

    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(ui_app, "DIST", tmp_path)
    seen = {"stopped": False, "run": None, "fail": False, "timers": []}

    class FakeLoop:
        def __init__(self, *_a):
            pass

        def start(self):
            pass

        def stop(self):
            seen["stopped"] = True

    def fake_run(_app, **kwargs):
        seen["run"] = kwargs
        if seen["fail"]:
            raise RuntimeError("boom")

    class FakeTimer:
        def __init__(self, delay, fn, args=()):
            seen["timers"].append((delay, fn, args))

        def start(self):
            seen["timers"][-1] += ("started",)

    from tradingagents.ui import scanloop

    monkeypatch.setattr(socket.socket, "connect_ex", lambda *_a: 1)  # the port is free
    monkeypatch.setattr(uvicorn, "run", fake_run)
    monkeypatch.setattr(scanloop, "ScanLoop", FakeLoop)
    monkeypatch.setattr(threading, "Timer", FakeTimer)
    monkeypatch.setattr(webbrowser, "open", lambda *_a: None)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: {"results_dir": str(tmp_path)})
    return seen


@pytest.mark.unit
def test_ctrl_c_is_not_held_by_an_open_stream_and_the_loop_stops(ui_run):
    cli.ui("VN30", port=8799, open_page=False)
    assert ui_run["run"]["host"] == "127.0.0.1"
    assert ui_run["run"]["timeout_graceful_shutdown"] == 2
    assert ui_run["stopped"]
    ui_run["stopped"], ui_run["fail"] = False, True
    with pytest.raises(RuntimeError):
        cli.ui("VN30", port=8799, open_page=False)
    assert ui_run["stopped"]


@pytest.mark.unit
def test_the_browser_opens_a_moment_after_the_server_starts(ui_run):
    cli.ui("VN30", port=8799, open_page=True)
    delay, _fn, args, *_ = ui_run["timers"][0]
    assert delay == 1.0 and args == ("http://127.0.0.1:8799",)


@pytest.fixture
def chart_client(tmp_path):
    from tests.test_ui_views import _chart_records

    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    _chart_records(config)
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.unit
def test_chart_route_returns_data(chart_client):
    r = chart_client.get("/api/chart/tcb")
    assert r.status_code == 200
    data = r.json()
    assert data["symbol"] == "TCB" and "candles" in data and "levels" in data


@pytest.mark.unit
def test_chart_route_unknown_symbol(chart_client):
    assert chart_client.get("/api/chart/XYZ").status_code == 404


@pytest.mark.unit
def test_chart_route_tf_param(chart_client):
    r = chart_client.get("/api/chart/TCB?tf=day&days=30")
    assert r.status_code == 200 and r.json()["tf"] == "day"


@pytest.mark.unit
def test_chart_route_is_get_only(chart_client):
    for method in (chart_client.post, chart_client.put, chart_client.delete):
        assert method("/api/chart/TCB").status_code == 405


def _stream(build):
    versions = iter([0, 1])
    answers = iter([False, True])

    async def disconnected():
        return next(answers)

    async def no_wait(_s):
        return None

    async def collect():
        return [c async for c in ui_app.sse_stream(lambda: next(versions, 1), build, disconnected,
                                                   sleep=no_wait, poll_s=1.0, keepalive_s=99.0)]

    return asyncio.run(collect())


@pytest.mark.unit
def test_stream_without_chart_sends_only_overview():
    assert _stream(lambda: {"day": "d"}) == ['event: overview\ndata: {"day": "d"}\n\n']


@pytest.mark.unit
def test_stream_with_chart_sends_a_second_event_and_strips_it_from_the_overview():
    chunks = _stream(lambda: {"day": "d", "_chart": {"symbol": "TCB"}})
    assert chunks == ['event: overview\ndata: {"day": "d"}\n\n', 'event: chart\ndata: {"symbol": "TCB"}\n\n']


@pytest.mark.unit
def test_events_build_adds_a_chart_only_with_a_symbol(chart_client, monkeypatch):
    builds = []

    def fake_stream(version, build, disconnected, **kw):
        builds.append(build)

        async def gen():
            yield ""
        return gen()

    monkeypatch.setattr(ui_app, "sse_stream", fake_stream)
    chart_client.get("/api/events")
    chart_client.get("/api/events?symbol=tcb")
    chart_client.get("/api/events?symbol=XYZ")
    plain, with_symbol, unknown = (b() for b in builds)
    assert "_chart" not in plain and "_chart" not in unknown
    assert with_symbol["_chart"]["symbol"] == "TCB"


# ---------------------------------------------------------------------------
# Replay routes
# ---------------------------------------------------------------------------


@pytest.fixture
def replay_client(tmp_path):
    from tradingagents.ui.replay import ReplayEngine

    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    engine = ReplayEngine()
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build", replay=engine)
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.unit
def test_replay_idle_before_start(replay_client):
    r = replay_client.get("/api/replay")
    assert r.status_code == 200
    assert r.json()["status"] == "idle"


@pytest.mark.unit
def test_replay_start_returns_snapshot(replay_client):
    r = replay_client.post("/api/replay/start", json={"capital": 5_000_000})
    assert r.status_code == 200
    assert r.json()["status"] in ("starting", "running", "done")


@pytest.mark.unit
def test_replay_stop(replay_client):
    replay_client.post("/api/replay/start", json={"capital": 5_000_000})
    r = replay_client.post("/api/replay/stop")
    assert r.json()["status"] == "idle"


@pytest.mark.unit
def test_replay_speed(replay_client):
    replay_client.post("/api/replay/start", json={"capital": 5_000_000, "speed": 100})
    r = replay_client.post("/api/replay/speed", json={"speed": 50})
    assert r.json()["speed"] == 50


@pytest.mark.unit
def test_replay_without_engine(client):
    """When no replay engine is configured, GET returns idle."""
    r = client.get("/api/replay")
    assert r.json()["status"] == "idle"


# ---------------------------------------------------------------------------
# Run command routes
# ---------------------------------------------------------------------------


@pytest.fixture
def run_client(tmp_path, monkeypatch):
    from tradingagents.ui.runner import CommandRunner

    from types import SimpleNamespace
    monkeypatch.setattr("tradingagents.daily.morning", lambda config, basket, book=None, **kw: SimpleNamespace(basket=basket, day="2026-11-12"))
    monkeypatch.setattr("tradingagents.daily.evening", lambda config, basket, book=None, **kw: SimpleNamespace(basket=basket, day="2026-11-12"))
    monkeypatch.setattr("tradingagents.daily.morning_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.evening_parts", lambda r: [])
    monkeypatch.setattr("tradingagents.daily.write_report", lambda *a, **kw: (None, None))
    monkeypatch.setattr("tradingagents.dataflows.vendors.tcbs.list_symbols", lambda basket: [])
    monkeypatch.setattr("tradingagents.rank.held_codes", lambda book: [])
    monkeypatch.setattr("tradingagents.collect.run", lambda config, symbols, **kw: None)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    runner = CommandRunner()
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build", runner=runner)
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.unit
def test_run_idle(run_client):
    assert run_client.get("/api/run").json()["status"] == "idle"


@pytest.mark.unit
def test_run_morning_and_done(run_client):
    import time

    r = run_client.post("/api/run/morning")
    assert r.status_code == 200
    assert r.json()["status"] == "started"
    time.sleep(0.3)
    assert run_client.get("/api/run").json()["status"] == "done"


@pytest.mark.unit
def test_run_invalid(run_client):
    assert run_client.post("/api/run/rank").status_code == 400


@pytest.mark.unit
def test_run_without_runner(client):
    assert client.get("/api/run").json()["status"] == "idle"
    assert client.post("/api/run/morning").status_code == 503


@pytest.mark.unit
def test_run_log_when_idle(run_client):
    r = run_client.get("/api/run/log")
    assert r.json() == {"lines": [], "total": 0}


@pytest.mark.unit
def test_run_log_without_runner(client):
    r = client.get("/api/run/log")
    assert r.json() == {"lines": [], "total": 0}


@pytest.mark.unit
def test_research_blank_ticker(run_client):
    r = run_client.post("/api/run/research", json={"ticker": ""})
    assert r.status_code == 400


@pytest.mark.unit
def test_research_without_runner(client):
    r = client.post("/api/run/research", json={"ticker": "TCB.VN"})
    assert r.status_code == 503


# -- Report routes -----------------------------------------------------------


@pytest.fixture
def reports_client(tmp_path):
    reports_dir = tmp_path / "final_reports"
    reports_dir.mkdir()
    (reports_dir / "DAILY-VN30-morning_2026-11-12_07-00-35.md").write_text("# Morning report")
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db"),
              "final_reports_dir": str(reports_dir)}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.unit
def test_reports_list(reports_client):
    r = reports_client.get("/api/reports")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["type"] == "morning"


@pytest.mark.unit
def test_report_read(reports_client):
    r = reports_client.get("/api/reports/DAILY-VN30-morning_2026-11-12_07-00-35.md")
    assert r.status_code == 200
    assert "Morning report" in r.json()["content"]


@pytest.mark.unit
def test_report_traversal(reports_client):
    r = reports_client.get("/api/reports/..passwd")
    assert r.status_code == 400


@pytest.mark.unit
def test_report_not_found(client):
    r = client.get("/api/reports/nonexistent.md")
    assert r.status_code == 404


# -- Login routes ------------------------------------------------------------

@pytest.fixture
def login_client(tmp_path, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "old", "api_key": "ak123", "signed_in_at": 1}')
    monkeypatch.setattr(tcbs, "AUTH_FILE", auth)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    return TestClient(app, base_url="http://127.0.0.1")


@pytest.mark.unit
def test_login_ready_with_key(login_client):
    r = login_client.get("/api/login/tcbs/ready")
    assert r.json() == {"has_api_key": True}


@pytest.mark.unit
def test_login_ready_without_key(tmp_path, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "old", "signed_in_at": 1}')
    monkeypatch.setattr(tcbs, "AUTH_FILE", auth)
    monkeypatch.delenv("TCBS_API_KEY", raising=False)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/login/tcbs/ready").json() == {"has_api_key": False}


@pytest.mark.unit
def test_login_success(login_client, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs
    monkeypatch.setattr(tcbs, "sign_in", lambda ak, otp: {"token": "new", "signed_in_at": 1.0})
    r = login_client.post("/api/login/tcbs", json={"otp": "123456"})
    assert r.status_code == 200
    assert r.json()["ok"] is True


@pytest.mark.unit
def test_login_no_api_key(tmp_path, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs
    auth = tmp_path / "auth.json"
    auth.write_text('{"token": "old", "signed_in_at": 1}')
    monkeypatch.setattr(tcbs, "AUTH_FILE", auth)
    monkeypatch.delenv("TCBS_API_KEY", raising=False)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "m.db")}
    app = ui_app.create_app(config, "VN30", loop=None, dist=tmp_path / "no-build")
    c = TestClient(app, base_url="http://127.0.0.1")
    r = c.post("/api/login/tcbs", json={"otp": "123456"})
    assert r.status_code == 400
    assert "API key" in r.json()["detail"]


@pytest.mark.unit
def test_login_no_otp(login_client):
    r = login_client.post("/api/login/tcbs", json={})
    assert r.status_code == 400
