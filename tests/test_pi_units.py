import configparser
import re
from pathlib import Path

PI = Path(__file__).resolve().parent.parent / "deploy" / "pi"
UNITS = PI / "systemd"
SERVICES = ["telegram", "ui", "deploy", "morning", "evening", "rank-watch"]
TIMERS = ["deploy", "morning", "evening", "rank-watch"]
BIN = "%h/TradingAgents/.venv/bin/tradingagents"


def load(name):
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read(UNITS / name, encoding="utf-8")
    return cp


def test_telegram_and_ui():
    t = load("tradingagents-telegram.service")["Service"]
    assert t["ExecStart"] == f"{BIN} telegram"
    assert t["Restart"] == "on-failure"
    u = load("tradingagents-ui.service")["Service"]
    assert u["ExecStart"] == f"{BIN} ui --port 8700"
    assert u["Restart"] == "always"
    for name in ("tradingagents-telegram.service", "tradingagents-ui.service"):
        assert load(name)["Install"]["WantedBy"] == "default.target"


def test_every_service_uses_repo_paths():
    for s in SERVICES:
        sec = load(f"tradingagents-{s}.service")["Service"]
        assert sec["WorkingDirectory"] == "%h/TradingAgents"
        assert sec["EnvironmentFile"] == "%h/TradingAgents/.env"


def test_long_running_services_installable_at_boot():
    for name in ("telegram", "ui"):
        cp = load(f"tradingagents-{name}.service")
        assert cp["Install"]["WantedBy"] == "default.target"


def test_deploy_unit_and_timer():
    sec = load("tradingagents-deploy.service")["Service"]
    assert sec["Type"] == "oneshot"
    assert sec["ExecStart"] == "%h/TradingAgents/deploy/pi/deploy.sh"
    tm = load("tradingagents-deploy.timer")["Timer"]
    assert tm["OnUnitActiveSec"] == "5min"
    assert tm["OnBootSec"]


def test_routine_timers_and_services():
    cal = {"morning": "08:15:00", "evening": "15:20:00", "rank-watch": "15:40:00"}
    for name, hhmm in cal.items():
        tm = load(f"tradingagents-{name}.timer")["Timer"]
        assert tm["OnCalendar"] == f"Mon..Fri *-*-* {hhmm} Asia/Ho_Chi_Minh"
        sec = load(f"tradingagents-{name}.service")["Service"]
        assert sec["Type"] == "oneshot"
        assert sec["ExecStart"] == f"{BIN} {name}"


def test_all_timers_not_persistent_and_installable():
    for name in TIMERS:
        cp = load(f"tradingagents-{name}.timer")
        assert cp["Timer"]["Persistent"] == "false"
        assert cp["Install"]["WantedBy"] == "timers.target"


def test_readme_headings():
    text = (PI / "README.md").read_text(encoding="utf-8")
    heads = [h.lower() for h in re.findall(r"^#+\s+(.*)$", text, re.M)]
    for want in [
        "cài đặt",
        "đăng nhập tcbs",
        "chép dữ liệu từ mac",
        "tắt trên mac",
        "cloudflare tunnel",
        "cloudflare access",
        "bật unit",
        "xem log",
        "quay về commit trước",
        "đổi đường dẫn",
    ]:
        assert any(want in h for h in heads), want
    for token in [
        "apt install git python3-venv chromium",
        'pip install -e ".[ui]"',
        "npm ci && npm run build",
        "disable --now tradingagents-deploy.timer",
        "rsync",
        "--exclude 'cache/'",
        "tradingagents down",
        "loginctl enable-linger",
        "systemctl --user enable --now",
        "journalctl --user",
        "deploy.log",
        "deploy.bad",
        "TRADINGAGENTS_UI_ALLOWED_HOSTS",
        "TRADINGAGENTS_CF_ACCESS_TEAM",
        "TRADINGAGENTS_CF_ACCESS_AUD",
    ]:
        assert token in text, token


def test_no_kill_file_or_docker():
    root = PI.parent.parent
    assert not (root / "KILL").exists()
    assert not list(PI.rglob("KILL"))
    assert not list(PI.rglob("Dockerfile*"))
    assert not list(PI.rglob("*compose*.y*ml"))
