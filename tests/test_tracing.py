"""Tracing: every routine is one Lookout run, and Lookout is optional."""

import sys

import pytest
from langchain_core.callbacks import BaseCallbackHandler

from tradingagents import tracing

NoOpTracer = pytest.importorskip("opentelemetry.trace").NoOpTracer


class Handler(BaseCallbackHandler):
    def __init__(self):
        self.roots = []

    def set_root_context(self, ctx):
        self.roots.append(ctx)


@pytest.fixture
def handler(monkeypatch):
    h = Handler()
    monkeypatch.setattr(tracing, "callbacks", lambda: [h])
    monkeypatch.setattr(tracing, "_tracer", lambda: NoOpTracer())
    monkeypatch.setattr(tracing, "_flush", lambda: None)
    return h


@pytest.mark.unit
def test_run_is_a_no_op_without_handlers(monkeypatch):
    def no_tracer():
        raise AssertionError("no tracer without handlers")

    monkeypatch.setattr(tracing, "_tracer", no_tracer)
    with tracing.run("morning"):
        pass


@pytest.mark.unit
def test_run_sets_the_root_context_on_each_handler(handler):
    with tracing.run("morning"):
        pass
    assert len([r for r in handler.roots if r is not None]) == 1


@pytest.mark.unit
def test_nested_run_keeps_the_outer_root(handler):
    with tracing.run("morning"), tracing.run("analyze"):
        pass
    assert len([r for r in handler.roots if r is not None]) == 1


@pytest.mark.unit
def test_a_concurrent_run_does_not_take_the_root(handler):
    import threading

    outer = tracing.run("rank")
    outer.__enter__()
    try:
        def scan():
            with tracing.run("scan"):
                pass

        thread = threading.Thread(target=scan)
        thread.start()
        thread.join()
    finally:
        outer.__exit__(None, None, None)
    assert len([r for r in handler.roots if r is not None]) == 1
    with tracing.run("morning"):  # once rank is over, the next run takes the root again
        pass
    assert len([r for r in handler.roots if r is not None]) == 2


@pytest.mark.unit
def test_run_survives_a_broken_tracer(handler, monkeypatch):
    class Broken:
        def start_span(self, name):
            raise RuntimeError("collector down")

    monkeypatch.setattr(tracing, "_tracer", lambda: Broken())
    ran = []
    with tracing.run("evening"):
        ran.append(1)
    assert ran == [1]


@pytest.mark.unit
def test_run_survives_a_broken_flush(handler, monkeypatch):
    def flush():
        raise RuntimeError("collector down")

    monkeypatch.setattr(tracing, "_flush", flush)
    with tracing.run("evening"):
        pass


@pytest.mark.unit
def test_run_reraises_the_routine_error(handler):
    with pytest.raises(ValueError, match="boom"), tracing.run("rank"):
        raise ValueError("boom")
    with tracing.run("rank"):  # the depth was reset: this is an outer run again
        pass
    assert len([r for r in handler.roots if r is not None]) == 2


@pytest.fixture
def captured(monkeypatch):
    from tradingagents.llm_clients import factory

    seen = {}
    monkeypatch.setattr(factory, "create_llm_client", lambda **kw: seen.update(kw))
    monkeypatch.setattr(factory, "build_llm_kwargs", lambda config: {})
    return seen


CONFIG = {"llm_provider": "openai", "quick_think_llm": "gpt-5.5", "deep_think_llm": "gpt-5.5"}


@pytest.mark.unit
def test_tier_client_carries_the_tracing_callbacks(monkeypatch, captured):
    from tradingagents.llm_clients import create_tier_client

    h = Handler()
    monkeypatch.setattr(tracing, "callbacks", lambda: [h])
    create_tier_client(CONFIG, "quick")
    assert captured["callbacks"] == [h]


@pytest.mark.unit
def test_tier_client_merges_without_duplicates(monkeypatch, captured):
    from tradingagents.llm_clients import create_tier_client

    h, s = Handler(), Handler()
    monkeypatch.setattr(tracing, "callbacks", lambda: [h])
    create_tier_client(CONFIG, "deep", callbacks=[s, h])
    assert captured["callbacks"] == [s, h]


@pytest.mark.unit
def test_tier_client_without_callbacks(captured):
    from tradingagents.llm_clients import create_tier_client

    create_tier_client(CONFIG, "quick")
    assert "callbacks" not in captured


class NamingTracer:
    def __init__(self):
        self.names = []

    def start_span(self, name):
        self.names.append(name)
        return NoOpTracer().start_span(name)


@pytest.mark.unit
def test_morning_and_evening_open_their_runs(handler, monkeypatch, tmp_path):
    from tests.test_daily import _evening, _plan
    from tests.test_rank import FakeLLM, _closes
    from tradingagents import daily

    tracer = NamingTracer()
    monkeypatch.setattr(tracing, "_tracer", lambda: tracer)
    config = {"results_dir": str(tmp_path)}
    _plan(config)
    index = {"VNINDEX": _closes([1700]), "VN30": _closes([1800])}
    daily.morning(config, "VN30", None, today="2026-11-03", news=False, index_bars=lambda c, t: index[c],
                  llm=FakeLLM(lambda p, s: pytest.fail("no model")))
    _evening(config, "2026-11-03")
    assert tracer.names == ["morning", "evening"]


@pytest.mark.unit
def test_every_routine_is_a_run():
    from tradingagents import rank, research
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    for fn in (rank.run, research.ingest, TradingAgentsGraph.propagate):
        assert hasattr(fn, "__wrapped__"), fn.__qualname__


@pytest.mark.unit
def test_with_tracing_merges_once(monkeypatch):
    h, s = Handler(), Handler()
    monkeypatch.setattr(tracing, "callbacks", lambda: [h])
    assert tracing.with_tracing([s, h]) == [s, h] and tracing.with_tracing(None) == [h]


class ToolHandler(Handler):
    def __init__(self):
        super().__init__()
        self.events = []

    def on_tool_start(self, serialized, input_str, **kw):
        self.events.append(("start", serialized["name"], input_str))

    def on_tool_end(self, output, **kw):
        self.events.append(("end", output))

    def on_tool_error(self, error, **kw):
        self.events.append(("error", str(error)))


@pytest.fixture
def tools(monkeypatch):
    h = ToolHandler()
    monkeypatch.setattr(tracing, "callbacks", lambda: [h])
    monkeypatch.setattr(tracing, "_tracer", lambda: NoOpTracer())
    monkeypatch.setattr(tracing, "_flush", lambda: None)
    return h


@tracing.tool("news")
def _fake_news(symbol, as_of, config=None):
    return f"{symbol} on {as_of}"


@pytest.mark.unit
def test_tool_reports_start_and_end_inside_a_run(tools):
    with tracing.run("rank"):
        assert _fake_news("HDB", "2026-11-26", config={"secret": "x"}) == "HDB on 2026-11-26"
    (start, name, given), end = tools.events
    assert (start, name) == ("start", "news") and "'HDB'" in given and "secret" not in given
    assert end == ("end", "HDB on 2026-11-26")


@pytest.mark.unit
def test_tool_is_silent_outside_a_run(tools):
    assert _fake_news("HDB", "2026-11-26") == "HDB on 2026-11-26"
    assert tools.events == []


@pytest.mark.unit
def test_tool_reports_the_error_and_reraises(tools):
    @tracing.tool("bars")
    def bars(code):
        raise RuntimeError("tcbs down")

    with tracing.run("rank"), pytest.raises(RuntimeError, match="tcbs down"):
        bars("VNINDEX")
    assert tools.events[-1] == ("error", "tcbs down")


@pytest.mark.unit
def test_tool_output_is_cut_to_2000(tools):
    @tracing.tool("big")
    def big():
        return "x" * 5000

    with tracing.run("rank"):
        assert len(big()) == 5000
    assert len(tools.events[-1][1]) == 2000


@pytest.mark.unit
def test_the_root_is_cleared_after_the_run(tools):
    with tracing.run("rank"):
        pass
    assert tools.roots[-1] is None


@pytest.mark.unit
def test_scan_opens_a_run_only_with_review(monkeypatch):
    from tradingagents import scan

    names = []

    class Recorder:
        def __init__(self, name):
            names.append(name)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(tracing, "run", Recorder)
    monkeypatch.setattr(scan, "_scan", lambda *a, **k: k["review"])
    assert scan.run({}, "VN30") is False and names == []
    assert scan.run({}, "VN30", review=True) is True and names == ["scan"]


@pytest.mark.unit
def test_routines_data_calls_are_tools():
    from tradingagents import daily, global_markets, rank, scan, screen

    for fn in (rank._news, rank._index_bars, rank.market_views, rank._recall, rank._prior_calls, rank.broker_views,
               screen.run_screen, screen.listing_metrics, global_markets.snapshot, daily._commentary,
               daily.overnight_news, scan.quotes):
        assert hasattr(fn, "__wrapped__"), fn.__qualname__


class RecordingSpan:
    def __init__(self):
        self.attrs = {}

    def set_attribute(self, key, value):
        self.attrs[key] = value

    def __getattr__(self, name):
        return lambda *a, **k: None


@pytest.mark.unit
def test_a_routine_run_carries_its_input_and_output(handler, monkeypatch):
    import json

    span = RecordingSpan()
    monkeypatch.setattr(tracing, "_tracer", lambda: type("T", (), {"start_span": lambda self, n: span})())

    @tracing.run("rank")
    def rank(config, basket, top=5):
        return f"{basket}: {top} picks"

    assert rank({"secret": "x"}, "VN30", top=3) == "VN30: 3 picks"
    assert json.loads(span.attrs["lookout.input"]) == "dict, 'VN30', top=3"
    assert json.loads(span.attrs["lookout.output"]) == "VN30: 3 picks"


@pytest.mark.unit
def test_callbacks_empty_when_lookout_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "lookout", None)
    assert tracing._make_callbacks() == []
