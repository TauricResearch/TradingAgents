"""DocGraph recall: past analyses published after a run and read back, point in time."""

import json

import pytest

from tradingagents.agents.context import get_recalled_analyses_from_state
from tradingagents.memory import docgraph
from tradingagents.memory.docgraph import DocgraphMemory, render_analysis

URL = "http://docgraph.test"


class _Resp:
    def __init__(self, body=None):
        self._body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self._body


class FakeServer:
    """Just enough of DocGraph's HTTP API: list, upload, delete, search."""

    def __init__(self, hits=()):
        self.docs, self.hits, self.calls = [], list(hits), []

    def get(self, url, params=None, timeout=None):
        self.calls.append(("get", url))
        return _Resp([d for d in self.docs if d["folder"] == params["folder"]])

    def post(self, url, json=None, files=None, data=None, timeout=None):
        self.calls.append(("post", url, json or data))
        if url.endswith("/api/search"):
            return _Resp({"results": self.hits})
        name, content, _ = files["file"]
        doc = {"id": f"doc_{len(self.docs)}", "filename": name, "folder": data["folder"],
               "tags": data["tags"].split(","), "content": content.decode()}
        self.docs.append(doc)
        return _Resp({"doc_id": doc["id"]})

    def delete(self, url, timeout=None):
        self.calls.append(("delete", url))
        self.docs = [d for d in self.docs if not url.endswith(d["id"])]
        return _Resp()


@pytest.fixture
def server(monkeypatch):
    fake = FakeServer()
    monkeypatch.setattr(docgraph, "requests", fake)
    return fake


STATE = {
    "company_of_interest": "FPT.VN",
    "trade_date": "2026-10-20",
    "market_report": "Giá trên EMA50.",
    "fundamentals_report": "ROE 28%.",
    "investment_plan": "Recommendation: Buy",
    "final_trade_decision": "**Rating**: Overweight\n\nTăng tỷ trọng dần.",
    "final_rating": "Overweight",
}


def _hit(date, text, ticker="FPT.VN"):
    return {"text": text, "tags": [ticker, f"date:{date}", "rating:Buy"]}


@pytest.mark.unit
def test_render_keeps_every_section_with_its_date_and_rating():
    md = render_analysis(STATE)
    assert md.startswith("# FPT.VN analysis of 2026-10-20")
    assert "Rating: Overweight" in md
    assert "## Portfolio Manager decision" in md and "ROE 28%." in md
    assert "## News analysis" not in md


@pytest.mark.unit
def test_disabled_touches_no_server(server):
    memory = DocgraphMemory({})
    assert memory.publish(STATE) is None
    assert memory.recall("FPT.VN", "2026-10-29") == ""
    assert server.calls == []


@pytest.mark.unit
def test_a_rerun_replaces_the_same_day_analysis(server):
    memory = DocgraphMemory({"docgraph_url": URL})
    memory.publish(STATE)
    memory.publish({**STATE, "final_trade_decision": "**Rating**: Sell"})
    assert len(server.docs) == 1
    doc = server.docs[0]
    assert doc["filename"] == "FPT.VN_2026-10-20.md"
    assert doc["tags"] == ["FPT.VN", "date:2026-10-20", "rating:Overweight"]
    assert "Rating**: Sell" in doc["content"]
    assert memory.publish(STATE, replace=False) is None


@pytest.mark.unit
def test_recall_reads_only_earlier_analyses_and_marks_known_outcomes(server):
    server.hits = [
        _hit("2026-10-29", "same day, must not leak"),
        _hit("2026-11-02", "future, must not leak"),
        _hit("2026-10-20", "thesis: margin recovery"),
        _hit("2026-10-24", "thesis: breakout above 120"),
        {"text": "untagged", "tags": ["FPT.VN"]},
    ]
    entries = [
        {"ticker": "FPT.VN", "date": "2026-10-20", "rating": "Buy", "pending": False,
         "raw": "+3.1%", "alpha": "+1.2%", "holding": "5d", "resolved": "2026-10-27"},
        {"ticker": "FPT.VN", "date": "2026-10-24", "rating": "Buy", "pending": False,
         "raw": "-2.0%", "alpha": "-1.0%", "holding": "5d", "resolved": "2026-10-31"},
    ]
    memory = DocgraphMemory({"docgraph_url": URL})
    out = memory.recall("FPT.VN", "2026-10-29", log_entries=entries, as_of="2026-10-29")

    assert "leak" not in out and "untagged" not in out
    assert out.index("2026-10-24") < out.index("2026-10-20")
    assert "[FPT.VN analysis of 2026-10-20 | rated Buy, then +3.1% raw, +1.2% alpha over 5d]" in out
    # Settled only after the trade date: not known to a backtest on that date.
    assert "[FPT.VN analysis of 2026-10-24 | outcome not yet known]" in out
    search = next(c for c in server.calls if c[1].endswith("/api/search"))
    assert search[2]["tags"] == ["FPT.VN"] and search[2]["folder"] == "tradingagents"


@pytest.mark.unit
def test_sync_logs_indexes_saved_runs_once(server, tmp_path):
    logs = tmp_path / "FPT.VN" / "TradingAgentsStrategy_logs"
    logs.mkdir(parents=True)
    (logs / "full_states_log_2026-10-20.json").write_text(json.dumps(STATE), encoding="utf-8")
    (logs / "full_states_log_2026-10-21.json").write_text(
        json.dumps({**STATE, "trade_date": "2026-10-21", "final_trade_decision": ""}), encoding="utf-8")
    memory = DocgraphMemory({"docgraph_url": URL})

    assert memory.sync_logs(tmp_path) == (1, 1)
    assert memory.sync_logs(tmp_path) == (0, 2)


@pytest.mark.unit
def test_prompt_block_is_empty_without_recalled_analyses():
    assert get_recalled_analyses_from_state({}) == ""
    block = get_recalled_analyses_from_state({"recalled_analyses": "[FPT.VN analysis of 2026-10-20 | x]\nthesis"})
    assert "Passages from earlier analyses of this instrument" in block and "thesis" in block


@pytest.mark.unit
def test_a_docgraph_outage_does_not_stop_the_memory_step(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from tradingagents.graph.trading_graph import TradingAgentsGraph
    from tradingagents.memory import TradingMemoryLog

    def down(*a, **k):
        raise ConnectionError("refused")

    monkeypatch.setattr(docgraph, "requests", SimpleNamespace(post=down, get=down, delete=down))
    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"memory_log_path": str(tmp_path / "m.md"), "docgraph_url": URL}
    graph.memory_log = TradingMemoryLog(graph.config)
    graph.docgraph = DocgraphMemory(graph.config)
    graph.settle_all_pending = lambda wait=True: SimpleNamespace(failed=[])

    out = graph._memory_step({"company_of_interest": "FPT.VN", "trade_date": "2026-10-20"})

    assert out["recalled_analyses"] == ""
    assert "DocGraph could not be read this run (ConnectionError)" in out["memory_note"]


def _report(dirpath, name, date, rating, summary, generated="2026-10-29 10:00:00"):
    (dirpath / name).write_text(
        f"# Trading Analysis Report: TCX.VN\n\n- Analysis date: {date}\n- Rating: {rating}\n"
        f"- Generated: {generated}\n\n## I. Analyst Team Reports\n\n### Market Analyst\nprice talk\n\n"
        f"## V. Portfolio Manager Decision\n\n### Portfolio Manager\n**Rating**: {rating}\n\n"
        f"**Executive Summary**: {summary}\n\n**Investment Thesis**: long text\n",
        encoding="utf-8",
    )


@pytest.fixture
def reports(tmp_path):
    d = tmp_path / "final_reports"
    d.mkdir()
    _report(d, "TCX.VN_2026-10-26_13-00-29.md", "2026-10-26", "Hold", "first take", "2026-10-26 13:00:29")
    _report(d, "TCX.VN_2026-10-26_23-24-31.md", "2026-10-26", "Underweight", "rerun take", "2026-10-26 23:24:31")
    _report(d, "TCX.VN_2026-10-28_09-50-00.md", "2026-10-28", "Underweight", "trim to 41 shares")
    _report(d, "TCX.VN_2026-10-29_10-13-02.md", "2026-10-29", "Sell", "today, not yet known")
    _report(d, "TCB.VN_2026-10-27_09-19-18.md", "2026-10-27", "Overweight", "another ticker")
    return d


@pytest.mark.unit
def test_track_record_reads_the_latest_report_per_date_before_the_trade_date(reports):
    entries = [{"ticker": "TCX.VN", "date": "2026-10-26", "rating": "Underweight", "pending": False,
                "raw": "-2.1%", "alpha": "-0.8%", "holding": "5d", "resolved": "2026-10-28",
                "reflection": "The trim was right;\nvolume confirmed it."}]
    memory = DocgraphMemory({"final_reports_dir": str(reports)})

    out = memory.track_record("TCX.VN", "2026-10-29", log_entries=entries, as_of="2026-10-29")

    assert out.index("[2026-10-28 | rated Underweight | outcome not yet known]") < out.index("[2026-10-26")
    assert "[2026-10-26 | rated Underweight | then -2.1% raw, -0.8% alpha over 5d]" in out
    assert "Summary: rerun take" in out and "first take" not in out  # the day's latest report
    assert "Lesson: The trim was right; volume confirmed it." in out
    assert "today, not yet known" not in out and "another ticker" not in out
    assert "long text" not in out  # the summary only
    # A lesson learned after the as-of date is not known yet.
    assert "then -2.1%" not in memory.track_record("TCX.VN", "2026-10-29", log_entries=entries, as_of="2026-10-27")


@pytest.mark.unit
def test_track_record_is_off_without_a_reports_dir_and_needs_no_server(server):
    assert DocgraphMemory({"docgraph_url": URL}).track_record("TCX.VN", "2026-10-29") == ""
    assert server.calls == []


@pytest.mark.unit
def test_recall_from_watched_reports_keeps_this_tickers_earlier_files(server, reports):
    server.hits = [
        {"filename": "TCX.VN_2026-10-29_10-13-02.md", "text": "same-day passage", "tags": []},
        {"filename": "TCB.VN_2026-10-27_09-19-18.md", "text": "other ticker passage", "tags": []},
        {"filename": "TCX.VN_2026-10-28_09-50-00.md", "text": "stop at 30.600", "tags": []},
        {"filename": "TCX.VN_2026-10-26_13-00-29.md", "text": "SMA50 resistance", "tags": []},
    ]
    memory = DocgraphMemory({"docgraph_url": URL, "final_reports_dir": str(reports)})

    out = memory.recall("TCX.VN", "2026-10-29")

    assert "stop at 30.600" in out and "SMA50 resistance" in out
    assert "same-day passage" not in out and "other ticker passage" not in out
    assert out.index("[TCX.VN analysis of 2026-10-28") < out.index("[TCX.VN analysis of 2026-10-26")
    body = server.calls[-1][2]
    assert "folder" not in body and "tags" not in body  # watcher files are untagged


@pytest.mark.unit
def test_every_debater_sees_earlier_calls(reports):
    from tradingagents.agents.context import get_prior_calls_from_state

    state = {"prior_calls": DocgraphMemory({"final_reports_dir": str(reports)}).track_record("TCX.VN", "2026-10-29")}
    assert "Earlier calls on this instrument" in get_prior_calls_from_state(state)
    assert get_recalled_analyses_from_state(state).startswith("**Earlier calls on this instrument**")
    assert get_prior_calls_from_state({}) == ""


@pytest.mark.unit
def test_a_finished_run_writes_its_final_report_instead_of_publishing(server, tmp_path):
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    from tradingagents.memory import TradingMemoryLog

    graph = object.__new__(TradingAgentsGraph)
    graph.config = {"memory_log_path": str(tmp_path / "m.md"), "docgraph_url": URL,
                    "final_reports_dir": str(tmp_path / "final")}
    graph.memory_log = TradingMemoryLog(graph.config)
    graph.docgraph = DocgraphMemory(graph.config)
    graph._log_state = lambda *a: None
    graph.run_settings = lambda: {}

    graph.record_decision("FPT.VN", "2026-10-20", STATE)

    [written] = (tmp_path / "final").iterdir()
    assert written.name.startswith("FPT.VN_") and "- Analysis date: 2026-10-20" in written.read_text()
    assert server.docs == []  # the folder watcher indexes it; no second copy over HTTP
    later = DocgraphMemory(graph.config).track_record("FPT.VN", "2026-10-29")
    assert later.startswith("[2026-10-20 | rated ")


@pytest.mark.unit
def test_an_agent_can_be_told_what_to_do_with_earlier_calls():
    from tradingagents.agents.context import get_prior_calls_from_state

    block = get_prior_calls_from_state({"prior_calls": "[2026-10-28 | rated Underweight | x]"}, "Judge the stop.")
    assert block.startswith("Judge the stop.\n**Earlier calls on this instrument**")
    assert get_prior_calls_from_state({}, "Judge the stop.") == ""
