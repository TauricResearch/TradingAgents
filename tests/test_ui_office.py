"""The office screen's data (``views.office`` and ``GET /api/office``): rooms, agents, attention,
activity and the price board, all from the records, the saved reports and the runner."""

import json
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from tests.test_ui_views import AFTER, DAY, IN_SESSION, _live, _records
from tradingagents import daily, rank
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
    assert body["attention"] == [{"level": "bad", "text": "Lệnh research lỗi: no model",
                                  "href": "#/control?section=run", "title": "Mở Điều khiển: khối nút lệnh"}]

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
    assert after["attention"] == [{"level": "bad", "text": "KILL đang bật — không mua mới",
                                  "href": "#/office?room=risk", "title": "Mở bảng Phòng Rủi ro"}]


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
    got = [(a["level"], a["href"], a["title"]) for a in body["attention"]]
    market = ("warn", "#/office?room=market", "Mở bảng Phòng Thị trường")
    run = ("#/control?section=run", "Mở Điều khiển: khối nút lệnh")
    assert got == [("bad", "#/control?section=login", "Mở Điều khiển: khối đăng nhập TCBS"),
                   ("bad", *run), ("bad", "#/office?room=risk", "Mở bảng Phòng Rủi ro"), ("bad", *run),
                   ("warn", "#/control", "Mở Điều khiển"), market, market, market,
                   ("warn", "#/chart/TCB", "Mở biểu đồ TCB")]
    assert list(body["attention"][0]) == ["level", "text", "href", "title"]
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
        {"at": "09:40", "text": "Lệnh collect đã xong", "href": "#/control?section=run",
         "title": "Mở Điều khiển: khối nút lệnh"},
        {"at": "09:30", "text": "Báo cáo phân tích FPT.VN", "href": f"#/control?report=FPT.VN_{DAY}_09-30-00.md",
         "title": f"Mở báo cáo FPT.VN_{DAY}_09-30-00.md"},
        {"at": "09:20", "text": "Bắt đầu lệnh collect", "href": "#/control?section=run",
         "title": "Mở Điều khiển: khối nút lệnh"},
        {"at": "09:10", "text": "TCB: vùng mua", "href": "#/chart/TCB", "title": "Mở biểu đồ TCB"}]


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
    assert body["activity"] == [{"at": "08:30", "text": "Bắt đầu lệnh morning",
                                  "href": "#/control?section=run", "title": "Mở Điều khiển: khối nút lệnh"}]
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
    assert [(a["level"], a["href"]) for a in after["attention"]] == [("bad", "#/office?room=risk")]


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


# --- the rooms' details ---------------------------------------------------------------------------

ROW_KEYS = {
    "index": ["code", "last", "change", "as_of"],
    "width": ["up", "down", "listings"],
    "breadth": ["above_ma50", "above_ma200", "up_20d"],
    "foreign": ["net", "source"],
    "stance": ["stance", "exposure_pct", "target_pct", "ranked_on"],
    "pick": ["symbol", "held", "action", "buy_on", "entry_zone", "stop"],
    "rerank": ["text"],
    "report": ["name", "type", "ticker", "basket", "at"],
    "position": ["symbol", "held", "shares", "price", "action", "buy_on", "entry_zone", "buy_today"],
    "kill": ["on"],
    "alert": ["level", "symbol", "alert_kind", "message", "at"],
    "totals": ["capital", "cash", "stocks", "unrealized", "day", "source", "as_of"],
    "holding": ["symbol", "shares", "cost", "price", "value", "weight", "unrealized_pct"],
}


def _details(body):
    """Each room's rows, after checking the shape every room and row must have."""
    out = {}
    for room in body["rooms"]:
        assert list(room) == ["id", "name", "href", "metrics", "note", "details"]
        assert isinstance(room["details"], list)
        for row in room["details"]:
            if row["kind"] == "analysis":
                flags = ["news", "sentiment"] if room["id"] == "news" else ["bull", "bear"]
                keys = ["ticker", "symbol", "at", "report", *flags, "rating"]
            else:
                keys = ROW_KEYS[row["kind"]]
            assert list(row) == ["kind", *keys, "href"]
            assert isinstance(row["href"], str) and row["href"]
        out[room["id"]] = room["details"]
    return out


def _of(rows, kind):
    return [r for r in rows if r["kind"] == kind]


def _nulls(kind):
    return dict.fromkeys(ROW_KEYS[kind])


@pytest.mark.unit
def test_an_empty_system_has_only_the_fixed_detail_rows(config):
    rooms = _details(views.office(config, "VN30", None, AFTER))
    index = {"last": None, "change": None, "as_of": None}
    assert rooms["market"] == [
        {"kind": "index", "code": "VNINDEX", **index, "href": "#/"},
        {"kind": "index", "code": "VN30", **index, "href": "#/"},
        {"kind": "width", **_nulls("width"), "href": "#/"},
        {"kind": "breadth", **_nulls("breadth"), "href": "#/"},
        {"kind": "foreign", **_nulls("foreign"), "href": "#/"}]
    assert rooms["strategy"] == [{"kind": "stance", **_nulls("stance"), "href": "#/control"}]
    assert rooms["risk"] == [{"kind": "kill", "on": False, "href": "#/"}]
    assert rooms["account"] == [{"kind": "totals", **_nulls("totals"), "href": "#/account"}]
    assert rooms["analysts"] == rooms["trading"] == rooms["news"] == rooms["debate"] == []


@pytest.mark.unit
def test_the_market_strategy_trading_risk_and_account_rows_follow_the_overview(config):
    _records(config)
    loop = _live(config)
    o = views.overview(config, "VN30", loop, IN_SESSION)
    body = views.office(config, "VN30", loop, IN_SESSION)
    rooms, metrics = _details(body), _rooms(body)
    vni, vn30, width, breadth, foreign = rooms["market"]
    assert (vni["code"], vni["last"], vni["change"], vni["as_of"]) == ("VNINDEX", 1730.0, 0.0027, f"{DAY} 09:58")
    assert (vn30["code"], vn30["last"], vn30["change"], vn30["as_of"]) == ("VN30", None, None, None)
    assert (width["up"], width["down"], width["listings"]) == (12, 15, 30)
    assert (breadth["above_ma50"], breadth["above_ma200"], breadth["up_20d"]) == (0.33, 0.23, 0.53)
    assert (foreign["net"], foreign["source"]) == (0.01, "live")

    stance, *picks = rooms["strategy"]
    assert stance == {"kind": "stance", "stance": "defensive", "exposure_pct": 30.0, "target_pct": 90.0,
                      "ranked_on": "2026-11-03", "href": "#/control"}
    tiles = {t["symbol"]: t for t in o["tiles"]}
    assert [(p["symbol"], p["stop"], p["href"]) for p in picks] == [
        ("HDB", 20_700.0, "#/chart/HDB"), ("GAS", 73_000.0, "#/chart/GAS")]
    for p in picks:
        assert all(p[k] == tiles[p["symbol"]][k] for k in ("held", "action", "buy_on", "entry_zone"))

    positions = rooms["trading"]
    assert [p["symbol"] for p in positions] == [t["symbol"] for t in o["tiles"]]
    assert [(p["shares"], p["held"]) for p in positions] == [(433.0, True), (None, False), (None, False)]
    assert positions[0]["price"] == 21_750
    assert sum(p["held"] for p in positions) == metrics["trading"]["Mã đang giữ"]
    assert sum(not p["held"] for p in positions) == metrics["trading"]["Mã trong kế hoạch"]

    assert rooms["risk"][1:] == [{"kind": "alert", "level": "watch", "symbol": "TCB", "alert_kind": "to_sell",
                                  "message": "cần bán", "at": "09:56", "href": "#/chart/TCB"}]

    totals, holding = rooms["account"]
    assert all(totals[k] == o["account"][k] for k in ROW_KEYS["totals"])
    assert (holding["symbol"], holding["shares"], holding["price"], holding["href"]) == (
        "TCB", 433.0, 21_750, "#/chart/TCB")
    assert holding["value"] == 433 * 21_750 and holding["cost"] == 22_909.0


@pytest.mark.unit
def test_the_holdings_come_by_symbol_and_the_foreign_flow_falls_back_to_the_close(config):
    _records(config)
    rooms = _details(views.office(config, "VN30", None, AFTER))
    assert [r["symbol"] for r in _of(rooms["account"], "holding")] == ["HDB", "TCB"]
    assert (rooms["market"][4]["net"], rooms["market"][4]["source"]) == (-0.057, "close")
    picks = {p["symbol"]: p for p in _of(rooms["strategy"], "pick")}
    assert picks["HDB"]["held"] is True and picks["GAS"]["held"] is False


@pytest.mark.unit
def test_the_picks_rerank_signals_buys_and_stops(config, monkeypatch):
    _records(config)
    real = views.overview

    def fake(*args, **kwargs):
        o = real(*args, **kwargs)
        o["rerank"] = ["b", "a"]
        for t in o["tiles"]:
            t["action"] = {"HDB": "add", "GAS": "buy", "TCB": "hold"}[t["symbol"]]
            if t["symbol"] == "HDB":
                t["stop"] = 19_999.0                # the account's stop outranks the pick's text
        return o

    monkeypatch.setattr(views, "overview", fake)
    body = views.office(config, "VN30", None, AFTER)
    rooms = _details(body)
    assert [r["kind"] for r in rooms["strategy"]] == ["stance", "pick", "pick", "rerank", "rerank"]
    assert [r["stop"] for r in _of(rooms["strategy"], "pick")] == [19_999.0, 73_000.0]
    assert [(r["text"], r["href"]) for r in _of(rooms["strategy"], "rerank")] == [
        ("b", "#/control"), ("a", "#/control")]
    assert {r["symbol"]: r["buy_today"] for r in rooms["trading"]} == {"TCB": False, "HDB": True, "GAS": True}
    assert sum(r["buy_today"] for r in rooms["trading"]) == _rooms(body)["trading"]["Lệnh mua hôm nay"] == 2


@pytest.mark.unit
def test_the_alert_rows_keep_the_overviews_order_and_link_to_their_listing(config):
    _scans(config, [{"at": "09:50", "level": "action", "symbol": "TCB", "kind": "stop", "message": "a"},
                    {"at": "09:51", "level": "info", "symbol": "HDB", "kind": "k", "message": "b"},
                    {"at": "09:52", "level": "watch", "symbol": "VNINDEX", "kind": "k", "message": "c"},
                    {"at": "09:53", "level": "action", "symbol": "VN30", "kind": "k", "message": "d"},
                    {"level": "watch"}, {"level": "action"}])
    body = views.office({**config, "risk_kill_switch": True}, "VN30", None, AFTER)
    kill, *alerts = _details(body)["risk"]
    assert kill == {"kind": "kill", "on": True, "href": "#/"}
    assert [(a["message"], a["href"]) for a in alerts] == [
        (None, "#/"), (None, "#/"), ("d", "#/"), ("c", "#/"), ("a", "#/chart/TCB")]
    assert alerts[0] == {"kind": "alert", "level": "action", "symbol": None, "alert_kind": None,
                         "message": None, "at": None, "href": "#/"}
    metrics = _rooms(body)["risk"]
    assert [a["level"] for a in alerts].count("action") == metrics["Cảnh báo hành động"] == 3
    assert [a["level"] for a in alerts].count("watch") == metrics["Cảnh báo theo dõi"] == 2


@pytest.mark.unit
def test_the_report_rows_are_todays_reports_newest_first(config):
    for name in (f"FPT.VN_{DAY}_09-00-00.md", f"DAILY-VN30-morning_{DAY}_08-00-00.md",
                 f"VN30_{DAY}_07-00-00.md", f"my notes_{DAY}_x.md", "TCB.VN_2026-11-06_09-00-00.md"):
        _report(config, name)
    folder = Path(config["final_reports_dir"]) / f"HPG.VN_{DAY}_11-30-00"
    folder.mkdir()
    (folder / "_index.md").write_text("x", encoding="utf-8")
    body = views.office(config, "VN30", None, AFTER)
    rows = _details(body)["analysts"]
    todays = [r for r in views.reports.list_reports(config) if r["date"] == DAY]
    assert [r["name"] for r in rows] == [r["name"] for r in todays]
    assert len(rows) == _rooms(body)["analysts"]["Báo cáo hôm nay"] == 5
    by_name = {r["name"]: r for r in rows}
    assert by_name[f"HPG.VN_{DAY}_11-30-00"]["at"] == "11:30"
    assert by_name[f"my notes_{DAY}_x.md"] == {
        "kind": "report", "name": f"my notes_{DAY}_x.md", "type": "other", "ticker": None, "basket": None,
        "at": None, "href": f"#/control?report=my%20notes_{DAY}_x.md"}
    assert by_name[f"DAILY-VN30-morning_{DAY}_08-00-00.md"]["basket"] == "VN30"
    assert by_name[f"FPT.VN_{DAY}_09-00-00.md"]["href"] == f"#/control?report=FPT.VN_{DAY}_09-00-00.md"
    assert len({r["href"] for r in rows}) == len(rows)


@pytest.mark.unit
def test_a_report_href_encodes_spaces_and_slashes():
    assert views._report_href("a b/c&d.md") == "#/control?report=a%20b%2Fc%26d.md"


@pytest.mark.unit
@pytest.mark.parametrize(("symbol", "href"), [
    ("fpt.vn", "#/chart/FPT"), ("FPT", "#/chart/FPT"), ("VNINDEX", "#/"), ("vn30", "#/"), ("HNX", "#/"),
    (None, "#/"), ("", "#/"), ("A B", "#/"), ("A/B", "#/")])
def test_a_symbol_href_is_a_chart_route_or_the_dashboard(symbol, href):
    assert views._symbol_href(symbol, {"HNX": {}}) == href


@pytest.mark.unit
def test_the_analysis_rows_are_each_listings_newest_by_ticker(config):
    _report(config, f"TCB.VN_{DAY}_11-00-00.md", None, sections=("Bear Researcher",))
    _report(config, f"FPT.VN_{DAY}_09-00-00.md", "Sell")
    _report(config, f"FPT.VN_{DAY}_13-05-00.md", "**Overweight**", sections=("News Analyst",))
    _report(config, "HPG.VN_2026-11-06_09-00-00.md")
    _report(config, f"DAILY-VN30-morning_{DAY}_08-00-00.md")
    bad = Path(config["final_reports_dir"]) / f"ACB.VN_{DAY}_10-00-00.md"
    bad.write_bytes(b"- Rating: Buy\n### News Analyst\n\xff")
    body = views.office(config, "VN30", None, AFTER)
    rooms, metrics = _details(body), _rooms(body)
    news, debate = rooms["news"], rooms["debate"]
    assert [r["ticker"] for r in news] == [r["ticker"] for r in debate] == ["ACB.VN", "FPT.VN", "TCB.VN"]
    name = f"FPT.VN_{DAY}_13-05-00.md"
    assert news[1] == {"kind": "analysis", "ticker": "FPT.VN", "symbol": "FPT", "at": "13:05", "report": name,
                       "news": True, "sentiment": False, "rating": "overweight",
                       "href": f"#/control?report={name}"}
    assert (news[0]["news"], news[0]["sentiment"], news[0]["rating"]) == (False, False, None)
    assert (debate[0]["bull"], debate[0]["bear"], debate[0]["rating"]) == (False, False, None)
    assert (debate[2]["bull"], debate[2]["bear"], debate[2]["rating"]) == (False, True, None)
    assert sum(r["news"] for r in news) == metrics["news"]["Mã có tin hôm nay"]
    assert sum(r["bull"] or r["bear"] for r in debate) == metrics["debate"]["Phiên tranh luận"]
    assert len({r["href"] for r in news}) == 3


@pytest.mark.unit
def test_partial_data_leaves_nulls(config, tmp_path):
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 1, "last_at": "09:58", "width": {"up": 0.4, "down": 0.5}, "alerts": [{"level": "watch"}]})
    daily.write_day(config, "VN30", "2026-11-06", "evening", {"breadth": {"above_ma50": 0.3}})
    folder = rank.rankings_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "VN30_2026-11-03_075537.json").write_text(json.dumps(
        {"as_of": "2026-11-03", "picks": [{"symbol": "GAS"}]}))
    del config["final_reports_dir"]
    response = _client(config, tmp_path).get("/api/office")
    assert response.status_code == 200
    rooms = _details(response.json())
    assert rooms["market"][2] == {"kind": "width", **_nulls("width"), "href": "#/"}
    assert rooms["market"][3] == {"kind": "breadth", "above_ma50": 0.3, "above_ma200": None, "up_20d": None,
                                  "href": "#/"}
    assert rooms["market"][4] == {"kind": "foreign", **_nulls("foreign"), "href": "#/"}
    assert rooms["strategy"][1] == {"kind": "pick", "symbol": "GAS", "held": False, "action": None,
                                    "buy_on": None, "entry_zone": None, "stop": None, "href": "#/chart/GAS"}
    assert rooms["risk"][1]["symbol"] is None
    assert rooms["analysts"] == rooms["news"] == rooms["debate"] == []


@pytest.mark.unit
def test_the_route_carries_the_details_and_writes_nothing(config, tmp_path):
    _records(config)
    _report(config, f"FPT.VN_{DAY}_10-00-00.md")
    before = _tree(tmp_path)
    body = _client(config, tmp_path).get("/api/office").json()
    assert body == json.loads(json.dumps(views.office(config, "VN30", None, AFTER)))
    assert all(_details(body).values())
    assert _tree(tmp_path) == before


@pytest.mark.unit
def test_a_foreign_host_gets_no_details(config, tmp_path):
    _records(config)
    response = _client(config, tmp_path).get("/api/office", headers={"host": "evil.example"})
    assert response.status_code == 400 and "details" not in response.text


def _ranked(config, picks, as_of="2026-11-03"):
    folder = rank.rankings_dir(config)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"VN30_{as_of}_075537.json").write_text(json.dumps({"as_of": as_of, "picks": picks}))


@pytest.mark.unit
@pytest.mark.parametrize(("width", "counts"), [
    ({"listings": 30, "up": 0.333, "down": 0.651}, (10, 20, 30)),   # shares are rounded to listings
    ({"listings": 30, "up": 0.0, "down": 1.0}, (0, 30, 30)),
    ({"listings": 30, "up": 0.4}, (12, None, 30)),
    ({"listings": 30, "down": 0.5}, (None, 15, 30)),
])
def test_the_width_row_counts_listings_and_leaves_what_is_missing_null(config, width, counts):
    daily.write_top(config, "VN30", DAY, "scans", {"runs": 1, "last_at": "09:58", "alerts": [], "width": width})
    row = _details(views.office(config, "VN30", None, AFTER))["market"][2]
    assert (row["up"], row["down"], row["listings"]) == counts


@pytest.mark.unit
@pytest.mark.parametrize(("live", "close", "expected"), [
    (0.0, -0.05, (0.0, "live")),        # a live flow of zero is known, not missing
    (None, 0.0, (0.0, "close")),
    (None, None, (None, None)),
])
def test_the_foreign_row_prefers_a_live_flow_even_of_zero(config, live, close, expected):
    daily.write_top(config, "VN30", DAY, "scans", {
        "runs": 1, "last_at": "09:58", "alerts": [], "width": {"listings": 30, "foreign_net": live}})
    daily.write_day(config, "VN30", "2026-11-06", "evening", {"breadth": {"foreign_net": close}})
    row = _details(views.office(config, "VN30", None, AFTER))["market"][4]
    assert (row["net"], row["source"]) == expected


@pytest.mark.unit
def test_the_index_trading_and_holding_rows_equal_their_sources(config):
    _records(config)
    account_rows = {}
    o = views.overview(config, "VN30", None, AFTER, account_rows=account_rows)
    rooms = _details(views.office(config, "VN30", None, AFTER))
    for row in rooms["market"][:2]:
        assert row["last"] is not None
        assert all(row[k] == o["indices"][row["code"]][k] for k in ("last", "change", "as_of"))
    for row, tile in zip(rooms["trading"], o["tiles"], strict=True):
        assert all(row[k] == tile[k] for k in ("symbol", "held", "price", "action", "buy_on", "entry_zone"))
        assert row["shares"] == (account_rows[row["symbol"]]["shares"] if row["held"] else None)
    for row in _of(rooms["account"], "holding"):
        source = account_rows[row["symbol"]]
        assert all(row[k] == source[k] for k in ROW_KEYS["holding"])
        assert row["weight"] is not None and row["unrealized_pct"] is not None


@pytest.mark.unit
def test_the_pick_rows_come_from_the_latest_ranking_in_its_order(config):
    _ranked(config, [{"symbol": "OLD", "stop": "10.000"}], as_of="2026-11-02")
    _ranked(config, [
        {"symbol": "VNM", "action": "buy", "buy_on": 2, "entry_zone": "60.000-62.000",
         "stop": "dưới 58.500, rồi 57.000"},
        {"symbol": "ACB", "action": "hold", "stop": "mất 5% hoặc VN-Index 900"},
        {"symbol": "FPT"}])
    o = views.overview(config, "VN30", None, AFTER)
    picks = _of(_details(views.office(config, "VN30", None, AFTER))["strategy"], "pick")
    assert [p["symbol"] for p in picks] == ["VNM", "ACB", "FPT"]
    assert [p["stop"] for p in picks] == [58_500.0, None, None]     # the first VND level, else null
    tiles = {t["symbol"]: t for t in o["tiles"]}
    for p in picks:
        assert all(p[k] == tiles[p["symbol"]][k] for k in ("held", "action", "buy_on", "entry_zone"))
    assert (picks[0]["action"], picks[0]["buy_on"], picks[0]["entry_zone"]) == ("buy", 2, [60_000.0, 62_000.0])
    assert picks[2]["entry_zone"] is None


@pytest.mark.unit
def test_the_rerank_rows_match_the_metric_from_the_records(config):
    daily.write_day(config, "VN30", "2026-11-06", "evening", {"rerank": ["x", "y"]})
    daily.write_top(config, "VN30", DAY, "scans", {"runs": 1, "last_at": "09:58", "alerts": [], "replan": ["y", "z"]})
    body = views.office(config, "VN30", None, AFTER)
    rows = _of(_details(body)["strategy"], "rerank")
    assert [r["text"] for r in rows] == ["x", "y", "z"]
    assert len(rows) == _rooms(body)["strategy"]["Tín hiệu xếp lại"]


@pytest.mark.unit
def test_analysis_rows_ignore_folders_inexact_headings_and_ratings_past_the_header(config):
    name = f"FPT.VN_{DAY}_09-00-00.md"
    folder = Path(config["final_reports_dir"])
    folder.mkdir(parents=True)
    (folder / name).write_text(
        "# Report\n\n### News Analyst (draft)\n## Sentiment Analyst\n### Bull Researcher notes\n"
        "### Bear Researcher\n" + "x" * 2100 + "\n- Rating: Buy\n", encoding="utf-8")
    for directory in (f"FPT.VN_{DAY}_15-00-00", f"HPG.VN_{DAY}_10-00-00"):    # not analyses to read
        (folder / directory).mkdir()
        (folder / directory / "_index.md").write_text("- Rating: Buy\n### News Analyst\n", encoding="utf-8")
    rooms = _details(views.office(config, "VN30", None, AFTER))
    [news], [debate] = rooms["news"], rooms["debate"]
    assert news["report"] == debate["report"] == name
    assert (news["news"], news["sentiment"], news["rating"]) == (False, False, None)
    assert (debate["bull"], debate["bear"], debate["rating"]) == (False, True, None)


@pytest.mark.unit
def test_in_each_room_different_listings_and_reports_have_different_links(config):
    _records(config)
    _scans(config, [{"at": "09:50", "level": "action", "symbol": s, "kind": "k", "message": s}
                    for s in ("TCB", "HDB", "GAS")])
    for ticker in ("FPT.VN", "TCB.VN"):
        _report(config, f"{ticker}_{DAY}_09-00-00.md")
    rooms = _details(views.office(config, "VN30", None, AFTER))
    for room, rows in rooms.items():
        links = {}
        for row in rows:
            if row["kind"] in ("pick", "position", "holding", "alert"):
                assert re.fullmatch(r"#/chart/[A-Z0-9]+", row["href"]), (room, row)
                links[row["symbol"]] = row["href"]
            elif row["kind"] in ("report", "analysis"):
                name = row.get("name") or row["report"]
                assert row["href"] == f"#/control?report={quote(name, safe='')}"
                links[name] = row["href"]
        assert len(set(links.values())) == len(links), room
    assert len({r["href"] for r in rooms["risk"][1:]}) == 3


@pytest.mark.unit
def test_a_reports_dir_that_does_not_exist_answers_with_empty_lists(config, tmp_path):
    _records(config)
    response = _client(config, tmp_path).get("/api/office")
    assert response.status_code == 200
    rooms = _details(response.json())
    assert rooms["analysts"] == rooms["news"] == rooms["debate"] == []
    assert not Path(config["final_reports_dir"]).exists()


@pytest.mark.unit
def test_the_route_on_an_empty_system_creates_nothing(config, tmp_path):
    before = _tree(tmp_path)
    response = _client(config, tmp_path).get("/api/office")
    assert response.status_code == 200
    assert response.json() == json.loads(json.dumps(views.office(config, "VN30", None, AFTER)))
    assert not Path(config["results_dir"]).exists()
    assert _tree(tmp_path) == before


@pytest.mark.unit
def test_the_details_open_market_db_no_more_than_the_overview_and_status_do(config, monkeypatch):
    _records(config)
    Path(config["market_db_path"]).touch()
    opened = []
    real = views.sqlite3.connect
    monkeypatch.setattr(views.sqlite3, "connect", lambda *a, **k: opened.append(a) or real(*a, **k))
    views.overview(config, "VN30", None, AFTER)
    views.status(config, None, AFTER)
    expected = len(opened)
    opened.clear()
    views.office(config, "VN30", None, AFTER)
    assert expected and len(opened) == expected


MARKET = ("#/office?room=market", "Mở bảng Phòng Thị trường")
RUN = ("#/control?section=run", "Mở Điều khiển: khối nút lệnh")


def _links(items):
    return [(i["href"], i["title"]) for i in items]


@pytest.mark.unit
def test_table_a_rows_for_attention(config, monkeypatch):
    monkeypatch.setattr(tcbs, "token_claims", lambda: {"exp": AFTER.timestamp() - 1})
    got = views.office(config, "VN30", None, AFTER)["attention"]
    assert _links(got) == [("#/control?section=login", "Mở Điều khiển: khối đăng nhập TCBS")]
    monkeypatch.undo()
    got = views.office(config, "VN30", _loop(LoopState(failures=3, error="boom")), IN_SESSION)["attention"]
    assert _links(got) == [RUN]
    got = views.office(config, "VN30", _loop(LoopState(book_error="x")), IN_SESSION)["attention"]
    assert _links(got) == [("#/control", "Mở Điều khiển")]
    got = views.office(config, "VN30", _loop(LoopState(), stale=True), IN_SESSION)["attention"]
    assert _links(got) == [MARKET]
    got = views.office(config, "VN30", _loop(LoopState(last_ok=IN_SESSION), stale=True), IN_SESSION)["attention"]
    assert _links(got) == [MARKET]


@pytest.mark.unit
@pytest.mark.parametrize(("symbol", "link"), [
    ("TCB", ("#/chart/TCB", "Mở biểu đồ TCB")), ("fpt.vn", ("#/chart/FPT", "Mở biểu đồ FPT")),
    ("VNINDEX", MARKET), ("VN30", MARKET), (None, MARKET), ("", MARKET), ("A B", MARKET), ("VN-30", MARKET)])
def test_alert_links_in_attention_and_activity(config, symbol, link):
    alert = {"at": "09:50", "level": "action", "kind": "stop", "message": "m"}
    if symbol is not None:
        alert["symbol"] = symbol
    _scans(config, [alert])
    body = views.office(config, "VN30", None, AFTER)
    assert _links(body["attention"]) == [link] and _links(body["activity"]) == [link]
    assert body["attention"][0]["text"] == f"{symbol}: m"


@pytest.mark.unit
def test_every_alert_level_links_in_activity_but_only_action_is_attention(config):
    _scans(config, [{"at": "09:50", "level": lv, "symbol": "TCB", "kind": "k", "message": "m"}
                    for lv in ("watch", "info")])
    body = views.office(config, "VN30", None, AFTER)
    assert body["attention"] == [] and _links(body["activity"]) == [("#/chart/TCB", "Mở biểu đồ TCB")] * 2


@pytest.mark.unit
def test_an_overview_index_key_links_to_the_market():
    assert views._alert_link({"symbol": "HNX"}, {"HNX": {}}) == MARKET
    assert views._alert_link({"symbol": "HNX"}, {}) == ("#/chart/HNX", "Mở biểu đồ HNX")


@pytest.mark.unit
def test_a_report_activity_names_its_report_in_the_link(config):
    name = f"my notes&x_{DAY}_09-00-00.md"
    _report(config, name)
    rows = views.office(config, "VN30", None, AFTER)["activity"]
    assert len(rows) == 1 and list(rows[0]) == ["at", "text", "href", "title"]
    assert rows[0]["href"] == f"#/control?report=my%20notes%26x_{DAY}_09-00-00.md"
    assert rows[0]["title"] == f"Mở báo cáo {name}"


@pytest.mark.unit
def test_a_report_folder_activity_links_to_it():
    name = f"dir_{DAY}_09-00-00"
    got = views._report_activity({"name": name, "type": "other", "ticker": "", "basket": "", "is_dir": True})
    assert got["href"] == f"#/control?report={name}" and got["title"] == f"Mở báo cáo {name}"


@pytest.mark.unit
def test_the_room_links_are_unchanged(config):
    _scans(config, [{"at": "09:50", "level": "action", "symbol": "A B", "kind": "x", "message": "m"}])
    body = views.office({**config, "risk_kill_switch": True}, "VN30", None, AFTER)
    rooms = {r["id"]: r for r in body["rooms"]}
    assert [d["href"] for d in rooms["risk"]["details"]] == ["#/", "#/"]
    assert [d["href"] for d in rooms["market"]["details"] if d["kind"] == "index"] == ["#/", "#/"]
