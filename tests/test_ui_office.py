"""The office screen's data (``views.office`` and ``GET /api/office``): rooms, agents, attention,
activity and the price board, all from the records, the saved reports and the runner."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.test_ui_views import AFTER, DAY, IN_SESSION, _live, _records
from tradingagents import daily
from tradingagents.dataflows.vendors import tcbs
from tradingagents.ui import views
from tradingagents.ui.scanloop import LoopState

ROOM_IDS = ["market", "strategy", "analysts", "trading", "risk", "account", "news", "debate"]
AGENT_IDS = ["scan", "morning", "evening", "collect", "research", "tcbs", "docgraph"]


@pytest.fixture
def config(tmp_path):
    return {"results_dir": str(tmp_path / "results"), "market_db_path": str(tmp_path / "market.db"),
            "final_reports_dir": str(tmp_path / "final")}


@pytest.fixture(autouse=True)
def signed_out(monkeypatch):
    monkeypatch.setattr(tcbs, "token_claims", lambda: {})
    monkeypatch.setattr(tcbs, "signed_in", lambda: False)


def _runner(status="idle", command=None, started_at=None, finished_at=None, error=None):
    record = {"status": status, "command": command, "started_at": started_at, "finished_at": finished_at,
              "error": error, "report": None}
    return SimpleNamespace(status=lambda: dict(record))


def _rooms(body):
    return {r["id"]: {m["label"]: m["value"] for m in r["metrics"]} for r in body["rooms"]}


def _notes(body):
    return {r["id"]: r["note"] for r in body["rooms"]}


def _states(body):
    return {a["id"]: a["state"] for a in body["agents"]}


def _report(config, name, rating="Buy", sections=("News Analyst", "Sentiment Analyst", "Bull Researcher")):
    folder = Path(config["final_reports_dir"])
    folder.mkdir(parents=True, exist_ok=True)
    head = "# Trading Analysis Report\n\n- Analysis date: x\n" + (f"- Rating: {rating}\n" if rating else "")
    (folder / name).write_text(head + "\n" + "\n\n".join(f"### {s}\ntext" for s in sections), encoding="utf-8")


def _scans(config, alerts):
    daily.write_top(config, "VN30", DAY, "scans", {"runs": 1, "last_at": "09:58", "replan": [], "alerts": alerts})


def _loop(state, in_session=True, stale=False):
    return SimpleNamespace(state=state, every=views.EVERY, in_session=lambda now, st=None: in_session,
                           stale=lambda now, st=None: stale)


@pytest.mark.unit
def test_an_empty_system_has_every_part_with_unknowns_as_null(config):
    body = views.office(config, "VN30", None, AFTER)
    assert list(body) == ["now", "day", "tower", "rooms", "agents", "attention", "activity", "llm", "host", "board"]
    assert [r["id"] for r in body["rooms"]] == ROOM_IDS
    rooms = _rooms(body)
    assert rooms["market"] == {"VNINDEX": None, "VN30": None, "Tăng/giảm": None}
    assert rooms["strategy"] == {"Quan điểm": None, "Tỷ trọng CP": None, "Mục tiêu": None,
                                 "Xếp hạng ngày": None, "Tín hiệu xếp lại": 0}
    assert rooms["analysts"] == {"Báo cáo hôm nay": 0, "Phân tích mã hôm nay": 0}
    assert rooms["trading"] == {"Mã trong kế hoạch": 0, "Mã đang giữ": 0, "Lệnh mua hôm nay": 0}
    assert rooms["risk"] == {"Cảnh báo hành động": 0, "Cảnh báo theo dõi": 0, "Khóa lệnh (KILL)": False}
    assert rooms["account"] == {"Tổng tài sản": None, "Lãi/lỗ chưa chốt": None, "Hôm nay": None}
    assert _notes(body)["strategy"] == "Chưa có kế hoạch"
    assert [a["id"] for a in body["agents"]] == AGENT_IDS and set(_states(body).values()) == {"off"}
    assert body["tower"] == {"agents_running": 0, "agents_total": 7, "attention": 0, "alerts": 0,
                             "reports_today": 0, "run": None}
    assert body["attention"] == [] and body["activity"] == []
    assert body["llm"] == {"provider": None, "deep": None, "quick": None}
    assert body["host"] == "127.0.0.1 · trên máy này"
    assert body["board"] == {"as_of": None, "kind": None, "rows": []}
    assert (body["day"], body["now"]) == (DAY, AFTER.isoformat(timespec="seconds"))


@pytest.mark.unit
def test_the_rooms_have_their_names_and_links(config):
    rooms = views.office(config, "VN30", None, AFTER)["rooms"]
    assert [(r["name"], r["href"]) for r in rooms] == [
        ("Phòng Thị trường", "#/"), ("Phòng Chiến lược", "#/control"), ("Phòng Phân tích", "#/control"),
        ("Phòng Giao dịch", "#/"), ("Phòng Rủi ro", "#/"), ("Phòng Tài khoản", "#/account"),
        ("Phòng Tin tức", "#/control"), ("Phòng Bull & Bear", "#/control")]


@pytest.mark.unit
def test_the_numbers_are_the_overviews(config):
    _records(config)
    loop = _live(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    body = views.office(config, "VN30", loop, IN_SESSION)
    rooms = _rooms(body)
    assert rooms["market"] == {"VNINDEX": o["indices"]["VNINDEX"]["change"], "VN30": None, "Tăng/giảm": "12/15"}
    assert rooms["strategy"]["Quan điểm"] == "defensive" and rooms["strategy"]["Xếp hạng ngày"] == "2026-11-03"
    assert (rooms["strategy"]["Tỷ trọng CP"], rooms["strategy"]["Mục tiêu"]) == (30.0, 90.0)
    assert rooms["trading"]["Mã đang giữ"] == 1 and rooms["trading"]["Mã trong kế hoạch"] == 2
    assert rooms["risk"]["Cảnh báo theo dõi"] == 1 and rooms["risk"]["Cảnh báo hành động"] == 0
    assert rooms["account"] == {"Tổng tài sản": o["account"]["capital"],
                                "Lãi/lỗ chưa chốt": o["account"]["unrealized"], "Hôm nay": o["account"]["day"]}
    assert _notes(body)["strategy"] is None and body["tower"]["alerts"] == len(o["alerts"]) == 2


@pytest.mark.unit
def test_buy_and_add_picks_and_rerank_signals_are_counted(config, monkeypatch):
    real = views.overview

    def fake(*args, **kwargs):
        o = real(*args, **kwargs)
        o["rerank"] = ["a", "b"]
        o["tiles"] = [{**t, "action": a, "held": False} for t, a in zip(
            [{"symbol": s, "price": None, "ref": None, "cost": None, "alert": False} for s in "ABCD"],
            ["buy", "add", "hold", None], strict=True)]
        return o

    monkeypatch.setattr(views, "overview", fake)
    rooms = _rooms(views.office(config, "VN30", None, AFTER))
    assert rooms["trading"]["Lệnh mua hôm nay"] == 2 and rooms["strategy"]["Tín hiệu xếp lại"] == 2


@pytest.mark.unit
def test_the_loop_state_is_read_once(config):
    _records(config)
    snapshot = _live(config).state
    reads = []

    class Loop:
        every = views.EVERY

        @property
        def state(self):
            reads.append(1)
            return snapshot

        def in_session(self, now, st=None):
            assert st is snapshot
            return True

        def stale(self, now, st=None):
            assert st is snapshot
            return False

    views.office(config, "VN30", Loop(), IN_SESSION)
    assert len(reads) == 1


@pytest.mark.unit
@pytest.mark.parametrize(("loop", "state"), [
    (None, "off"),
    (_loop(LoopState()), "running"),
    (_loop(LoopState(), in_session=False), "ready"),
    (_loop(LoopState(failures=3, error="boom"), in_session=False), "blocked"),
    (_loop(LoopState(failures=3, error="boom")), "blocked"),
])
def test_the_scan_agent(config, loop, state):
    assert _states(views.office(config, "VN30", loop, IN_SESSION))["scan"] == state


@pytest.mark.unit
def test_the_run_agents_follow_the_runner(config):
    body = views.office(config, "VN30", None, AFTER, _runner("running", "evening", "15:30"))
    states = _states(body)
    assert states["evening"] == "running" and states["morning"] == states["collect"] == states["research"] == "ready"
    assert body["tower"]["agents_running"] == 1 and body["tower"]["run"]["command"] == "evening"

    body = views.office(config, "VN30", None, AFTER, _runner("error", "research", "15:00", "15:05", "no model"))
    research = next(a for a in body["agents"] if a["id"] == "research")
    assert research["state"] == "blocked" and research["detail"] == "no model"
    assert _states(body)["morning"] == "ready"
    assert body["attention"] == [{"level": "bad", "text": "Lệnh research lỗi: no model", "href": "#/control"}]

    body = views.office(config, "VN30", None, AFTER, _runner())
    assert {_states(body)[c] for c in ("morning", "evening", "collect", "research")} == {"ready"}
    assert body["activity"] == [] and body["tower"]["run"]["status"] == "idle"


@pytest.mark.unit
@pytest.mark.parametrize(("offset", "signed", "state"), [(1800, True, "ready"), (-60, True, "blocked"),
                                                         (None, False, "off")])
def test_the_tcbs_agent(config, monkeypatch, offset, signed, state):
    monkeypatch.setattr(tcbs, "token_claims", lambda: {} if offset is None else {"exp": AFTER.timestamp() + offset})
    monkeypatch.setattr(tcbs, "signed_in", lambda: signed)
    body = views.office(config, "VN30", None, AFTER)
    assert _states(body)["tcbs"] == state
    assert [a["level"] for a in body["attention"]] == (["bad"] if state == "blocked" else [])


@pytest.mark.unit
def test_docgraph_and_the_models_come_from_the_config(config):
    body = views.office({**config, "docgraph_url": "http://127.0.0.1:8088", "llm_provider": "anthropic",
                         "deep_think_llm": "d", "quick_think_llm": "q"}, "VN30", None, AFTER)
    assert _states(body)["docgraph"] == "ready"
    assert body["llm"] == {"provider": "anthropic", "deep": "d", "quick": "q"}


@pytest.mark.unit
def test_kill_shows_in_risk_and_attention_but_changes_no_agent(config):
    before = views.office(config, "VN30", None, AFTER, _runner())
    after = views.office({**config, "risk_kill_switch": True}, "VN30", None, AFTER, _runner())
    assert after["agents"] == before["agents"]
    assert _rooms(after)["risk"]["Khóa lệnh (KILL)"] is True
    assert after["attention"] == [{"level": "bad", "text": "KILL đang bật — không mua mới", "href": "#/"}]


@pytest.mark.unit
def test_attention_comes_in_its_order(config, monkeypatch):
    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": IN_SESSION.timestamp() - 1})
    _scans(config, [{"at": "09:50", "level": "action", "symbol": "TCB", "kind": "stop", "message": "cắt lỗ"},
                    {"at": "09:52", "level": "watch", "symbol": "HDB", "kind": "move", "message": "x"},
                    {"at": "09:54", "level": "action", "symbol": "VNINDEX", "kind": "fall", "message": "giảm"},
                    {"at": "09:56", "level": "action", "symbol": "VN30", "kind": "cross_cut", "message": "thủng"}])
    loop = _loop(LoopState(failures=3, error="boom", book_error="no book"), stale=True)
    body = views.office({**config, "risk_kill_switch": True}, "VN30", loop, IN_SESSION,
                        _runner("error", "morning", "08:30", "08:31", "bad"))
    got = [(a["level"], a["href"]) for a in body["attention"]]
    assert got == [("bad", "#/control"), ("bad", "#/control"), ("bad", "#/"), ("bad", "#/control"),
                   ("warn", "#/control"), ("warn", "#/"), ("warn", "#/"), ("warn", "#/"), ("warn", "#/chart/TCB")]
    texts = [a["text"] for a in body["attention"]]
    assert "TCBS" in texts[0] and "boom" in texts[1] and "KILL" in texts[2] and "morning" in texts[3]
    assert "no book" in texts[4] and "Số liệu cũ" in texts[5] and texts[-1] == "TCB: cắt lỗ"
    assert body["tower"]["attention"] == 9 and body["tower"]["alerts"] == 4


@pytest.mark.unit
def test_activity_merges_alerts_runs_and_reports_newest_first(config):
    _scans(config, [{"at": "09:10", "level": "info", "symbol": "TCB", "kind": "in_zone", "message": "vùng mua"}])
    _report(config, f"FPT.VN_{DAY}_09-30-00.md")
    _report(config, "FPT.VN_2026-11-06_11-00-00.md")
    body = views.office(config, "VN30", None, AFTER, _runner("done", "collect", "09:20", "09:40"))
    assert body["activity"] == [
        {"at": "09:40", "text": "Lệnh collect đã xong", "href": "#/control"},
        {"at": "09:30", "text": "Báo cáo phân tích FPT.VN", "href": "#/control"},
        {"at": "09:20", "text": "Bắt đầu lệnh collect", "href": "#/control"},
        {"at": "09:10", "text": "TCB: vùng mua", "href": "#/chart/TCB"}]


@pytest.mark.unit
def test_a_failed_run_is_an_activity(config):
    body = views.office(config, "VN30", None, AFTER, _runner("error", "collect", "09:20", "09:20", "no net"))
    assert [i["text"] for i in body["activity"]] == ["Lệnh collect lỗi: no net", "Bắt đầu lệnh collect"]


@pytest.mark.unit
def test_activity_keeps_the_twenty_newest(config):
    _scans(config, [{"at": f"09:{m:02d}", "level": "info", "symbol": "TCB", "kind": "k", "message": str(m)}
                    for m in range(25)])
    _report(config, f"FPT.VN_{DAY}_14-00-00.md")
    activity = views.office(config, "VN30", None, AFTER)["activity"]
    assert len(activity) == 20 and activity[0]["at"] == "14:00" and activity[-1]["at"] == "09:06"
    assert [i["at"] for i in activity] == sorted((i["at"] for i in activity), reverse=True)


@pytest.mark.unit
@pytest.mark.parametrize("folder", [None, "missing", "empty"])
def test_no_analysis_today_leaves_the_news_and_debate_rooms_at_zero(config, tmp_path, folder):
    if folder is None:
        del config["final_reports_dir"]
    elif folder == "empty":
        (tmp_path / "final").mkdir()
    body = views.office(config, "VN30", None, AFTER)
    rooms = _rooms(body)
    assert rooms["news"] == {"Mã có tin hôm nay": 0, "Mã có tâm lý hôm nay": 0, "Mã phân tích gần nhất": None}
    assert rooms["debate"] == {"Phiên tranh luận": 0, "Nghiêng Bull": 0, "Trung lập": 0,
                               "Nghiêng Bear": 0, "Chưa rõ": 0}
    assert _notes(body)["news"] == _notes(body)["debate"] == "Chưa có phân tích hôm nay"


@pytest.mark.unit
def test_every_rating_falls_in_one_group(config):
    ratings = ["Buy", "**overweight**", "HOLD", "Underweight", " Sell ", "REVIEW", "n/a", None, "Strong Buy"]
    for i, rating in enumerate(ratings):
        _report(config, f"AA{i}.VN_{DAY}_10-00-0{i}.md", rating)
    body = views.office(config, "VN30", None, AFTER)
    assert _rooms(body)["debate"] == {"Phiên tranh luận": 9, "Nghiêng Bull": 2, "Trung lập": 1,
                                      "Nghiêng Bear": 2, "Chưa rõ": 4}
    assert _notes(body)["news"] is None and _notes(body)["debate"] is None


@pytest.mark.unit
def test_a_rating_past_the_header_is_not_read(config):
    _report(config, f"FPT.VN_{DAY}_10-00-00.md", None, sections=())
    path = Path(config["final_reports_dir"]) / f"FPT.VN_{DAY}_10-00-00.md"
    path.write_text("x" * 2000 + "\n- Rating: Buy\n", encoding="utf-8")
    assert _rooms(views.office(config, "VN30", None, AFTER))["debate"]["Chưa rõ"] == 1


@pytest.mark.unit
def test_only_the_newest_analysis_of_a_listing_counts(config):
    _report(config, f"FPT.VN_{DAY}_09-00-00.md", "Sell")
    _report(config, f"FPT.VN_{DAY}_13-00-00.md", "Buy", sections=("Bear Researcher",))
    _report(config, f"TCB.VN_{DAY}_11-00-00.md", "Hold", sections=("News Analyst", "Market Analyst"))
    body = views.office(config, "VN30", None, AFTER)
    rooms = _rooms(body)
    assert rooms["news"] == {"Mã có tin hôm nay": 1, "Mã có tâm lý hôm nay": 0, "Mã phân tích gần nhất": "FPT.VN"}
    assert rooms["debate"] == {"Phiên tranh luận": 1, "Nghiêng Bull": 1, "Trung lập": 1,
                               "Nghiêng Bear": 0, "Chưa rõ": 0}
    assert rooms["analysts"] == {"Báo cáo hôm nay": 3, "Phân tích mã hôm nay": 3}
    assert body["tower"]["reports_today"] == 3


@pytest.mark.unit
def test_other_days_and_other_kinds_are_not_analyses(config):
    _report(config, "FPT.VN_2026-11-06_09-00-00.md")
    _report(config, f"DAILY-VN30-morning_{DAY}_08-00-00.md")
    _report(config, f"DAILY-VN30-evening_{DAY}_15-30-00.md")
    _report(config, f"VN30_{DAY}_07-00-00.md")
    _report(config, "notes.md")
    folder = Path(config["final_reports_dir"]) / f"HPG.VN_{DAY}_09-00-00"
    folder.mkdir()
    (folder / "_index.md").write_text("### News Analyst\n", encoding="utf-8")
    rooms = _rooms(views.office(config, "VN30", None, AFTER))
    assert rooms["news"]["Mã có tin hôm nay"] == 0 and rooms["news"]["Mã phân tích gần nhất"] is None
    assert sum(rooms["debate"].values()) == 0


@pytest.mark.unit
def test_an_unreadable_report_counts_as_unclear_with_no_sections(config):
    folder = Path(config["final_reports_dir"])
    folder.mkdir()
    (folder / f"FPT.VN_{DAY}_10-00-00.md").write_bytes(b"- Rating: Buy\n### News Analyst\n\xff\xfe")
    _report(config, f"TCB.VN_{DAY}_09-00-00.md")
    locked = folder / f"HPG.VN_{DAY}_08-00-00.md"
    _report(config, locked.name)
    real = Path.read_text

    def read_text(self, *args, **kwargs):
        if self == locked:
            raise PermissionError("denied")
        return real(self, *args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "read_text", read_text)
        rooms = _rooms(views.office(config, "VN30", None, AFTER))
    assert rooms["news"]["Mã có tin hôm nay"] == 1
    assert rooms["debate"]["Chưa rõ"] == 2 and rooms["debate"]["Nghiêng Bull"] == 1


@pytest.mark.unit
def test_the_board_lists_the_holdings_by_symbol_with_the_overviews_numbers(config):
    _records(config)
    o = views.overview(config, "VN30", None, AFTER)
    board = views.office(config, "VN30", None, AFTER)["board"]
    assert (board["as_of"], board["kind"]) == (o["account"]["as_of"], o["account"]["source"]) == ("2026-11-06", "close")
    assert [r["symbol"] for r in board["rows"]] == ["HDB", "TCB"]           # GAS is only planned
    tiles = {t["symbol"]: t for t in o["tiles"]}
    account = {r["symbol"]: r for r in views.account(config, "VN30", None, AFTER)["rows"]}
    for row in board["rows"]:
        tile, held = tiles[row["symbol"]], account[row["symbol"]]
        assert (row["price"], row["ref"], row["cost"], row["alert"]) == (
            tile["price"], tile["ref"], tile["cost"], tile["alert"])
        assert (row["shares"], row["unrealized_pct"]) == (held["shares"], held["unrealized_pct"])
        assert row["change"] == pytest.approx(row["price"] - row["ref"])
        assert row["change_pct"] == pytest.approx(row["price"] / row["ref"] - 1)


@pytest.mark.unit
def test_the_board_in_the_session_marks_an_alert(config):
    _records(config)
    [tcb] = views.office(config, "VN30", _live(config), IN_SESSION)["board"]["rows"]
    assert (tcb["symbol"], tcb["shares"], tcb["price"], tcb["ref"], tcb["alert"]) == ("TCB", 433, 21_750, 21_650, True)


@pytest.mark.unit
def test_an_account_that_holds_nothing_has_an_empty_board(config):
    daily.write_day(config, "VN30", "2026-11-06", "evening", {"account": {"cash": 1.0, "positions": {}}})
    board = views.office(config, "VN30", None, AFTER)["board"]
    assert board == {"as_of": "2026-11-06", "kind": "close", "rows": []}


@pytest.mark.unit
@pytest.mark.parametrize(("price", "ref"), [(100.0, None), (100.0, 0), (None, 100.0)])
def test_the_board_has_no_change_without_a_price_and_a_reference(config, monkeypatch, price, ref):
    real = views.overview

    def fake(*args, **kwargs):
        o = real(*args, **kwargs)
        o["tiles"] = [{"symbol": "AAA", "held": True, "price": price, "ref": ref, "cost": None,
                       "alert": False, "action": None}]
        return o

    monkeypatch.setattr(views, "overview", fake)
    [row] = views.office(config, "VN30", None, AFTER)["board"]["rows"]
    assert row["change"] is None and row["change_pct"] is None
    assert row["shares"] is None and row["unrealized_pct"] is None


def _client(config, tmp_path, **kwargs):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from tradingagents.ui import app as ui_app

    app = ui_app.create_app(config, "VN30", now=lambda: AFTER, dist=tmp_path / "no-build", **kwargs)
    return TestClient(app, base_url="http://127.0.0.1")


def _tree(root):
    return {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in Path(root).rglob("*")}


@pytest.mark.unit
def test_the_route_answers_and_writes_nothing(config, tmp_path):
    _records(config)
    _report(config, f"FPT.VN_{DAY}_10-00-00.md")
    before = _tree(tmp_path)
    response = _client(config, tmp_path, runner=_runner("running", "morning", "08:30")).get("/api/office")
    assert response.status_code == 200
    body = response.json()
    built = views.office(config, "VN30", None, AFTER, _runner("running", "morning", "08:30"))
    assert body == json.loads(json.dumps(built))
    assert body["tower"]["run"]["command"] == "morning"
    assert _tree(tmp_path) == before


@pytest.mark.unit
def test_the_route_answers_with_no_records_and_creates_none(config, tmp_path):
    client = _client(config, tmp_path)
    assert client.get("/api/office").status_code == 200
    assert not Path(config["results_dir"]).exists()
    assert client.post("/api/office").status_code == 405


@pytest.mark.unit
def test_the_route_refuses_a_foreign_host(config, tmp_path):
    response = _client(config, tmp_path).get("/api/office", headers={"host": "evil.example"})
    assert response.status_code == 400


@pytest.mark.unit
def test_a_section_counts_only_on_a_line_that_is_exactly_its_heading(config):
    name = f"FPT.VN_{DAY}_10-00-00.md"
    _report(config, name, sections=())
    path = Path(config["final_reports_dir"]) / name
    path.write_text("#### News Analyst\n### News Analyst (draft)\n  ### Sentiment Analyst\n"
                    "see ### Bull Researcher\n### Bear Researchers\n", encoding="utf-8")
    rooms = _rooms(views.office(config, "VN30", None, AFTER))
    assert (rooms["news"]["Mã có tin hôm nay"], rooms["news"]["Mã có tâm lý hôm nay"]) == (0, 0)
    assert rooms["debate"]["Phiên tranh luận"] == 0 and rooms["debate"]["Chưa rõ"] == 1

    path.write_bytes(b"- Rating: Hold\r\n### News Analyst\r\n### Sentiment Analyst\r\n### Bear Researcher\r\n")
    rooms = _rooms(views.office(config, "VN30", None, AFTER))
    assert (rooms["news"]["Mã có tin hôm nay"], rooms["news"]["Mã có tâm lý hôm nay"]) == (1, 1)
    assert rooms["debate"]["Phiên tranh luận"] == 1 and rooms["debate"]["Trung lập"] == 1


@pytest.mark.unit
@pytest.mark.parametrize("command", ["morning", "evening", "collect", "research"])
@pytest.mark.parametrize(("status", "state"), [("running", "running"), ("error", "blocked"), ("done", "ready")])
def test_each_run_agent_takes_the_state_of_its_own_command_only(config, command, status, state):
    runner = _runner(status, command, "09:00", None if status == "running" else "09:05",
                     "boom" if status == "error" else None)
    states = _states(views.office(config, "VN30", None, AFTER, runner))
    assert states[command] == state
    assert {states[c] for c in {"morning", "evening", "collect", "research"} - {command}} == {"ready"}


@pytest.mark.unit
def test_a_run_in_progress_is_one_activity_and_the_tower_copies_it(config):
    runner = _runner("running", "morning", "08:30")
    body = views.office(config, "VN30", None, AFTER, runner)
    assert body["activity"] == [{"at": "08:30", "text": "Bắt đầu lệnh morning", "href": "#/control"}]
    assert body["tower"]["run"] == runner.status() and body["attention"] == []


@pytest.mark.unit
def test_the_kill_file_turns_the_lock_on(config):
    before = views.office(config, "VN30", None, AFTER, _runner())
    folder = Path(config["results_dir"])
    folder.mkdir(parents=True)
    (folder / "KILL").touch()
    after = views.office(config, "VN30", None, AFTER, _runner())
    assert after["agents"] == before["agents"]
    assert _rooms(after)["risk"]["Khóa lệnh (KILL)"] is True
    assert [(a["level"], a["href"]) for a in after["attention"]] == [("bad", "#/")]


@pytest.mark.unit
def test_each_rooms_metrics_come_in_their_order(config):
    rooms = views.office(config, "VN30", None, AFTER)["rooms"]
    assert [[m["label"] for m in r["metrics"]] for r in rooms] == [
        ["VNINDEX", "VN30", "Tăng/giảm"],
        ["Quan điểm", "Tỷ trọng CP", "Mục tiêu", "Xếp hạng ngày", "Tín hiệu xếp lại"],
        ["Báo cáo hôm nay", "Phân tích mã hôm nay"],
        ["Mã trong kế hoạch", "Mã đang giữ", "Lệnh mua hôm nay"],
        ["Cảnh báo hành động", "Cảnh báo theo dõi", "Khóa lệnh (KILL)"],
        ["Tổng tài sản", "Lãi/lỗ chưa chốt", "Hôm nay"],
        ["Mã có tin hôm nay", "Mã có tâm lý hôm nay", "Mã phân tích gần nhất"],
        ["Phiên tranh luận", "Nghiêng Bull", "Trung lập", "Nghiêng Bear", "Chưa rõ"]]


@pytest.mark.unit
def test_the_analysts_room_counts_every_report_of_the_day_and_no_other(config):
    for name in (f"FPT.VN_{DAY}_09-00-00.md", f"DAILY-VN30-morning_{DAY}_08-00-00.md",
                 f"VN30_{DAY}_07-00-00.md", "TCB.VN_2026-11-06_09-00-00.md",
                 "DAILY-VN30-evening_2026-11-06_15-30-00.md"):
        _report(config, name)
    body = views.office(config, "VN30", None, AFTER)
    assert _rooms(body)["analysts"] == {"Báo cáo hôm nay": 3, "Phân tích mã hôm nay": 1}
    assert body["tower"]["reports_today"] == 3 and len(body["activity"]) == 3


@pytest.mark.unit
def test_the_overview_is_built_once_and_the_account_and_quotes_are_not_asked_for(config, monkeypatch):
    _records(config)
    loop = _live(config)
    calls, asked, real = [], [], views.overview

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(views, "overview", counted)
    for name in ("book", "portfolio", "list_symbols", "all_matches"):
        monkeypatch.setattr(tcbs, name, lambda *a, _name=name, **k: asked.append(_name))
    views.office(config, "VN30", loop, IN_SESSION, _runner())
    assert len(calls) == 1 and asked == []


@pytest.mark.unit
def test_every_agent_has_a_name_a_known_state_and_a_text_or_no_detail(config):
    for runner in (None, _runner(), _runner("error", "morning", "08:30", "08:31", "x")):
        for agent in views.office(config, "VN30", _loop(LoopState()), IN_SESSION, runner)["agents"]:
            assert set(agent) == {"id", "name", "state", "detail"}
            assert agent["name"] and agent["state"] in {"ready", "running", "blocked", "off"}
            assert agent["detail"] is None or isinstance(agent["detail"], str)


@pytest.mark.unit
def test_in_the_session_the_route_agrees_with_the_overview_route(config, tmp_path):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from tradingagents.ui import app as ui_app

    _records(config)
    app = ui_app.create_app(config, "VN30", loop=_live(config), now=lambda: IN_SESSION, dist=tmp_path / "no-build")
    before = _tree(tmp_path)
    client = TestClient(app, base_url="http://127.0.0.1")
    o, body = client.get("/api/overview").json(), client.get("/api/office").json()
    assert _tree(tmp_path) == before
    assert (body["now"], body["day"]) == (o["now"], o["day"])
    assert (body["board"]["as_of"], body["board"]["kind"]) == (o["account"]["as_of"], o["account"]["source"])
    assert body["board"]["kind"] == "live"
    held = {t["symbol"]: t for t in o["tiles"] if t["held"]}
    assert [r["symbol"] for r in body["board"]["rows"]] == sorted(held)
    for row in body["board"]["rows"]:
        assert all(row[k] == held[row["symbol"]][k] for k in ("price", "ref", "cost", "alert"))
    rooms = _rooms(body)
    assert rooms["market"]["VNINDEX"] == o["indices"]["VNINDEX"]["change"]
    assert rooms["account"]["Tổng tài sản"] == o["account"]["capital"]
    assert body["tower"]["alerts"] == len(o["alerts"])
