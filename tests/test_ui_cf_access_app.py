import socket
import threading
import webbrowser

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from cli import main as cli  # noqa: E402
from tradingagents.ui import app as ui_app  # noqa: E402
from tradingagents.ui.cf_access import AccessVerifier  # noqa: E402

from .test_ui_cf_access import AUD, KEY, NOW, OTHER, TEAM, jwk, token  # noqa: E402

PUB = "ta.example.com"
BODY = {"error": "cloudflare access required"}


def make_app(tmp_path, fetch=None, public=(PUB,), access="verifier"):
    (tmp_path / "index.html").write_text("<html>ui</html>")
    if access == "verifier":
        access = AccessVerifier(TEAM, AUD, fetch or (lambda: [jwk(KEY, "k1")]), lambda: NOW)
    config = {"results_dir": str(tmp_path), "market_db_path": str(tmp_path / "market.db")}
    return ui_app.create_app(config, "VN30", loop=None, dist=tmp_path, public_hosts=public, access=access)


def get(app, path, host, jwt=None, method="GET"):
    headers = {"Host": host}
    if jwt is not None:
        headers["Cf-Access-Jwt-Assertion"] = jwt
    return TestClient(app, base_url="http://127.0.0.1").request(method, path, headers=headers)


def test_no_public_hosts_foreign_host_is_400(tmp_path):
    app = make_app(tmp_path, public=(), access=None)
    assert get(app, "/api/overview", "evil.example").status_code == 400
    assert get(app, "/api/overview", "127.0.0.1").status_code == 200


def test_foreign_host_400_even_with_valid_jwt(tmp_path):
    app = make_app(tmp_path)
    assert get(app, "/api/overview", "evil.example").status_code == 400
    assert get(app, "/api/overview", "evil.example", token(KEY)).status_code == 400


def test_public_host_needs_a_jwt(tmp_path):
    r = get(make_app(tmp_path), "/api/overview", PUB)
    assert r.status_code == 403 and r.json() == BODY


def test_valid_jwt_passes(tmp_path):
    assert get(make_app(tmp_path), "/api/overview", PUB, token(KEY)).status_code == 200


@pytest.mark.parametrize("tok", [
    lambda: token(OTHER),
    lambda: token(KEY, aud=["other"]),
    lambda: token(KEY, exp=NOW - 1),
    lambda: token(KEY, iss="https://other.cloudflareaccess.com"),
    lambda: "abc",
    lambda: "",
    lambda: token(KEY, alg="none"),
    lambda: token(KEY, alg="HS256"),
    lambda: token(KEY, kid="unknown"),
])
def test_single_fault_jwt_is_403(tmp_path, tok):
    r = get(make_app(tmp_path), "/api/overview", PUB, tok())
    assert r.status_code == 403 and r.json() == BODY


@pytest.mark.parametrize("fetch", [lambda: 1 / 0, lambda: "garbage", lambda: None, lambda: [1, "x"]])
def test_failing_key_fetch_is_403_and_local_still_works(tmp_path, fetch):
    app = make_app(tmp_path, fetch)
    r = get(app, "/api/overview", PUB, token(KEY))
    assert r.status_code == 403 and r.json() == BODY
    assert get(app, "/api/overview", "127.0.0.1").status_code == 200


def test_a_raising_verifier_is_403_not_500(tmp_path):
    class Boom:
        def verify(self, _t):
            raise RuntimeError("x")
    r = get(make_app(tmp_path, access=Boom()), "/api/overview", PUB, "t")
    assert r.status_code == 403 and r.json() == BODY


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "127.0.0.1:8700"])
def test_local_hosts_are_not_checked(tmp_path, host):
    assert get(make_app(tmp_path), "/api/overview", host).status_code == 200


def test_host_is_normalised(tmp_path):
    app = make_app(tmp_path, public=("TA.Example.com",))
    assert get(app, "/api/overview", "TA.Example.com:443").status_code == 403
    assert get(app, "/api/overview", "TA.Example.com:443", token(KEY)).status_code == 200


@pytest.mark.parametrize("method,path", [
    ("GET", "/"), ("GET", "/api/events"), ("POST", "/api/login/tcbs"), ("POST", "/api/run/research"),
    ("POST", "/api/replay/start"), ("GET", "/api/status"), ("GET", "/api/nope"),
])
def test_every_path_is_403_without_jwt(tmp_path, method, path):
    r = get(make_app(tmp_path), path, PUB, method=method)
    assert r.status_code == 403 and r.json() == BODY


def test_static_page_with_jwt(tmp_path):
    r = get(make_app(tmp_path), "/", PUB, token(KEY))
    assert r.status_code == 200 and "ui" in r.text


def test_public_hosts_without_access_raises(tmp_path):
    with pytest.raises(ValueError):
        make_app(tmp_path, access=None)


# -- the ui command ---------------------------------------------------------------

@pytest.fixture
def ui_cli(monkeypatch, tmp_path):
    import uvicorn

    from tradingagents.ui import scanloop

    (tmp_path / "index.html").write_text("<html></html>")
    monkeypatch.setattr(ui_app, "DIST", tmp_path)
    seen = {"run": None, "loop": 0, "create": None, "cfg": {"results_dir": str(tmp_path)}}

    class FakeLoop:
        def __init__(self, *_a):
            seen["loop"] += 1

        def start(self):
            pass

        def stop(self):
            pass

    def fake_create(*_a, **kw):
        seen["create"] = kw
        return object()

    monkeypatch.setattr(socket.socket, "connect_ex", lambda *_a: 1)
    monkeypatch.setattr(uvicorn, "run", lambda _a, **kw: seen.__setitem__("run", kw))
    monkeypatch.setattr(scanloop, "ScanLoop", FakeLoop)
    monkeypatch.setattr(ui_app, "create_app", fake_create)
    monkeypatch.setattr(threading, "Timer", lambda *a, **k: None)
    monkeypatch.setattr(webbrowser, "open", lambda *_a: None)
    monkeypatch.setattr("tradingagents.dataflows.config.get_config", lambda: seen["cfg"])
    return seen


def run_ui():
    from typer.testing import CliRunner
    return CliRunner().invoke(cli.app, ["ui"])


@pytest.mark.parametrize("cfg,name", [
    ({"ui_allowed_hosts": PUB, "cf_access_aud": "a"}, "TRADINGAGENTS_CF_ACCESS_TEAM"),
    ({"ui_allowed_hosts": PUB, "cf_access_team": "t"}, "TRADINGAGENTS_CF_ACCESS_AUD"),
])
def test_ui_refuses_public_host_without_access_settings(ui_cli, cfg, name):
    ui_cli["cfg"].update(cfg)
    r = run_ui()
    assert r.exit_code != 0
    assert name in r.output and "thiếu" in r.output
    assert ui_cli["run"] is None and ui_cli["loop"] == 0 and ui_cli["create"] is None


def test_ui_passes_public_settings(ui_cli):
    ui_cli["cfg"].update({"ui_allowed_hosts": PUB, "cf_access_team": "t", "cf_access_aud": "a"})
    assert run_ui().exit_code == 0
    assert ui_cli["create"]["public_hosts"] == (PUB,)
    assert isinstance(ui_cli["create"]["access"], AccessVerifier)
    assert ui_cli["run"]["host"] == "127.0.0.1"


def test_ui_unset_means_no_public_hosts(ui_cli):
    assert run_ui().exit_code == 0
    assert ui_cli["create"]["public_hosts"] == () and ui_cli["create"]["access"] is None
    assert ui_cli["run"]["host"] == "127.0.0.1"
