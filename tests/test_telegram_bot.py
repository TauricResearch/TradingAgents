"""The Telegram bot: who it answers, what costs is confirmed, and that the token stays hidden."""

from types import SimpleNamespace

import pytest
import requests

from tradingagents import telegram_bot as tg

ME, STRANGER = 111, 999


class Http:
    def __init__(self, updates=None):
        self.calls, self.updates = [], updates or []

    def __call__(self, method, data, files=None, timeout=60):
        self.calls.append((method, data, files))
        if method == "getUpdates":
            return {"ok": True, "result": self.updates}
        return {"ok": True, "result": {}}

    def sent(self):
        return [d["text"] for m, d, _f in self.calls if m == "sendMessage"]


class Fake:
    def __init__(self):
        self.ran, self.notes = [], []

    def __getattr__(self, name):
        def command(args):
            self.ran.append((name, args))
            return f"{name} done", None
        return command


def _message(text, sender=ME, kind="private"):
    return {"update_id": 5, "message": {"text": text, "from": {"id": sender}, "chat": {"id": sender, "type": kind}}}


def _bot(allowed=frozenset({ME}), commands=None):
    http = Http()
    return tg.Bot("SECRET", commands or Fake(), set(allowed), http=http, sleep=lambda s: None), http


@pytest.mark.unit
def test_only_the_allowed_user_is_answered_in_a_private_chat():
    bot, http = _bot()
    bot.handle(_message("/scan", STRANGER), block=True)
    bot.handle(_message("/scan", ME, "group"), block=True)
    assert bot.commands.ran == [] and http.calls == []
    bot.handle(_message("/scan"), block=True)
    assert bot.commands.ran == [("scan", [])] and "scan done" in http.sent()


@pytest.mark.unit
def test_with_no_list_it_only_tells_a_sender_their_id():
    bot, http = _bot(allowed=())
    bot.handle(_message("/rank ok", STRANGER), block=True)
    assert bot.commands.ran == [] and f"ID của bạn: {STRANGER}" in http.sent()[0]


@pytest.mark.unit
def test_plain_text_never_runs_anything_and_unknown_commands_are_refused():
    bot, http = _bot()
    bot.handle(_message("hãy bán hết TCB đi"), block=True)
    bot.handle(_message("/order TCB"), block=True)
    assert bot.commands.ran == [] and http.sent()[0].startswith("Lệnh:") and "Không có lệnh /order" in http.sent()[1]
    assert "order" not in bot.table and "buy" not in bot.table and "sell" not in bot.table


@pytest.mark.unit
def test_one_job_at_a_time():
    bot, http = _bot()
    bot.running = "rank"
    bot.handle(_message("/scan"), block=True)
    assert bot.commands.ran == [] and "Đang chạy /rank" in http.sent()[0]


@pytest.mark.unit
def test_what_costs_needs_ok_and_a_valid_symbol(tmp_path, monkeypatch):
    from tradingagents import daily, rank

    commands = tg.Commands({"results_dir": str(tmp_path)})
    monkeypatch.setattr(rank, "run", lambda *a, **k: pytest.fail("not without ok"))
    monkeypatch.setattr(daily, "deep_analysis", lambda *a, **k: pytest.fail("not without ok"))
    assert "/rank ok" in commands.rank([])[0]
    assert "/analyze TCB ok" in commands.analyze(["tcb"])[0] and "Dùng:" in commands.analyze(["../x", "ok"])[0]
    monkeypatch.setattr(commands, "book", lambda: None)
    monkeypatch.setattr(daily, "deep_analysis", lambda c, code, day, book: {"rating": "Hold", "decision": "wait"})
    assert commands.analyze(["TCB.VN", "ok"])[0] == "TCB: Hold\n\nwait"


@pytest.mark.unit
def test_old_commands_are_dropped_at_start():
    bot, http = _bot()
    http.updates = [_message("/rank ok")]
    bot.drop_waiting()
    assert bot.offset == 6 and bot.commands.ran == []


@pytest.mark.unit
def test_the_token_stays_out_of_chat_and_logs(caplog):
    bot, http = _bot()

    def boom(args):
        raise RuntimeError("https://api.telegram.org/botSECRET/x failed")

    bot.table["scan"] = boom
    bot.handle(_message("/scan"), block=True)
    assert "SECRET" not in http.sent()[0] and "***" in http.sent()[0] and bot.running is None

    def offline(method, data, *a):
        raise requests.ConnectionError("https://api.telegram.org/botSECRET/getUpdates")

    bot.http = offline
    caplog.clear()
    assert bot._call("getUpdates", {}) == {} and "SECRET" not in caplog.text


@pytest.mark.unit
def test_a_long_reply_is_split_at_line_ends():
    pieces = tg.split_message("\n".join(["x" * 1000] * 9), limit=4000)
    assert len(pieces) == 3 and all(len(p) <= 4000 for p in pieces)
    assert all(len(p) <= 100 for p in tg.split_message("y" * 250, limit=100)) and tg.split_message("") == ["(trống)"]


@pytest.mark.unit
def test_a_report_page_is_sent_by_its_run_s_name(tmp_path):
    page = tmp_path / "reports" / "DAILY-VN30-morning_20261104_080000" / "complete_report.html"
    page.parent.mkdir(parents=True)
    page.write_text("<html>")
    commands = tg.Commands({"results_dir": str(tmp_path)})
    text, path = commands.report(["morning"])
    assert path == page and tg.Commands({"results_dir": str(tmp_path)}).report(["evening"])[1] is None
    bot, http = _bot()
    bot.send_file(ME, path)
    method, _data, files = http.calls[0]
    assert method == "sendDocument" and files["document"][0] == "DAILY-VN30-morning_20261104_080000.html"
    assert "Dùng:" in commands.report(["x"])[0]


@pytest.mark.unit
def test_an_unreadable_account_is_told_and_the_reply_goes_on(tmp_path, monkeypatch):
    from tradingagents.dataflows.vendors import tcbs

    def expired():
        raise RuntimeError("token expired")

    monkeypatch.setattr(tcbs, "portfolio", expired)
    commands = tg.Commands({"results_dir": str(tmp_path)})
    assert commands.book() is None and "login tcbs" in commands.notes[0]
    assert tg.allowed_users("111, 222") == {111, 222} and tg.allowed_users("") == set()


@pytest.mark.unit
def test_replies_read_as_lines():
    assert "Chưa có kế hoạch" in tg.plan_text(None)
    alert = SimpleNamespace(new=True, level="action", symbol="TCB", message="giá dưới cắt lỗ")
    scan = SimpleNamespace(at="10:00", indices={"VNINDEX": {"last": 1700.0, "change": -0.01}}, width={"up": 0.5, "down": 0.3, "foreign_net": -0.02},
                           alerts=[alert], replan=["VN-Index giảm"], executions_added=1)
    text = tg.scan_text(scan)
    assert "[MỚI] CẦN XỬ LÝ - TCB: giá dưới cắt lỗ" in text and "Có thể cần xếp hạng lại" in text and "1 lệnh khớp" in text


@pytest.mark.unit
def test_the_command_needs_a_token(monkeypatch):
    from typer.testing import CliRunner

    from cli.main import app

    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    result = CliRunner().invoke(app, ["telegram"])
    assert result.exit_code == 1 and "BotFather" in result.output


@pytest.mark.unit
def test_the_morning_and_evening_replies_read_the_routines_real_results(tmp_path):
    import pandas as pd

    from tests.test_daily import ROWS, _closes, _plan
    from tests.test_rank import _book
    from tradingagents import daily, paper

    config = {"results_dir": str(tmp_path)}
    _plan(config, as_of="2026-11-03")
    paper.start(config, "VN30", 10_000_000, day="2026-11-03")
    index = {"VNINDEX": _closes([1700], start="2026-11-04"), "VN30": _closes([1800], start="2026-11-04")}
    world = lambda *a: pd.Series([100.0, 99.0], index=pd.to_datetime(["2026-11-02", "2026-11-03"]))  # noqa: E731
    book = _book(10_000_000, TCB=433)
    morning = daily.morning(config, "VN30", book, today="2026-11-04", news=False, holdings=False, world_closes=world,
                            index_bars=lambda c, t: index[c], price={"HDB": 21_800, "TCB": 21_400}.get)
    morning.review = daily.HoldingsReview(summary="TCB is the account.", positions=[
        daily.HoldingStrategy(symbol="TCB", action="trim", conviction=4, stop=20_350, reason="r", change_if="c")])
    morning.alerts = [daily.NewsAlert(symbol="TCB", severity="high", headline="h", why="w")]
    morning.deep_suggested = [{"symbol": "TCB", "why": ["92% of capital"]}]
    text = tg.morning_text(morning)
    assert "Thế giới: S&P 500 -1.00%" in text and "BÁN TCB" in text and "TCB: bán bớt (4/5), cắt lỗ 20,350" in text
    assert "CAO TCB: h. w" in text and "Nên phân tích sâu: TCB (92% of capital)" in text

    evening = daily.evening(config, "VN30", book, today="2026-11-04", index_bars=lambda c, t: index[c], rows=ROWS, holdings=False,
                            price={"HDB": 21_800, "TCB": 21_400}.get, paper_minutes=lambda c, d: None, paper_bar=lambda c, d: None)
    text = tg.evening_text(evening)
    assert "VN30 2026-11-04: VNINDEX 1,700.00" in text and "Trên MA50 50%" in text and "Tài khoản ảo: " in text
    assert "Lệnh sáng nay: 0/" in text and "Kế hoạch giữ nguyên" in text


@pytest.mark.unit
def test_the_menu_is_registered_at_start_and_every_entry_is_a_command():
    import json

    bot, http = _bot()
    bot.set_menu()
    method, data, _files = http.calls[0]
    menu = json.loads(data["commands"])
    assert method == "setMyCommands" and {"command": "scan", "description": "Quét giá trong phiên so với kế hoạch"} in menu
    assert all(1 <= len(m["description"]) <= 256 and m["command"].islower() for m in menu)
    assert {m["command"] for m in menu} == set(bot.table) | {"help"}
