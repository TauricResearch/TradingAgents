"""Web UI Dashboard for TradingAgents.

Runs a local web server (pure standard library http.server) providing an
interactive web browser UI to configure runs, monitor agent progress in real time
without terminal truncation, and view/download full markdown and HTML reports.
Supports 4 specialized financial modules:
1. Equities Ticker Analysis (Multi-agent institutional workflow)
2. Indian Mutual Funds Analysis (AMFI NAV, returns, risk profiling)
3. Indian ETF Screener (Tracking error, liquidity, 52-week range)
4. Indian Stock Portfolio Analyzer (Valuation, HHI concentration, rebalancing)
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import threading
import time
import warnings
import webbrowser
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from langchain_core.callbacks import BaseCallbackHandler

from cli.config import dashboard_llm_config
from cli.display import classify_message_type
from cli.market_config import DEFAULT_MARKET, INDIA_STOCK_SUFFIX, MARKETS
from cli.models import AnalystType, AssetType
from tradingagents.dataflows.date_window import is_historical
from tradingagents.dataflows.vendors.indian_equities import completion_quote, equity_quote
from tradingagents.graph.trading_graph import TradingAgentsGraph, _validate_trade_date
from tradingagents.report_html import (
    _COMPANY,
    _CSS,
    _LOGO,
    _ORG,
    _PROJECT,
    _markdown,
    render_report,
)
from tradingagents.reporting import _report_parts, format_duration, write_report_tree

# Suppress pandas deprecation warnings emitted by external vendor libraries (e.g. yfinance)
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning, module="^yfinance")
warnings.filterwarnings("ignore", message=".*inplace.*")
try:
    import pandas as pd

    if hasattr(pd, "errors") and hasattr(pd.errors, "PandasDeprecationWarning"):
        warnings.filterwarnings("ignore", category=pd.errors.PandasDeprecationWarning)
    if hasattr(pd, "errors") and hasattr(pd.errors, "Pandas4Warning"):
        warnings.filterwarnings("ignore", category=pd.errors.Pandas4Warning)
except Exception:
    pass


def build_html_report(final_state: dict, ticker: str, settings: dict | None = None) -> str:
    """Render the full standalone HTML report for equities analysis."""
    parts = _report_parts(final_state)
    return render_report(ticker, final_state, settings, parts)


def render_portfolio_html_report(results: dict[str, Any], analyzer: Any = None) -> str:
    """Render a standalone Tauric Research styled HTML report for portfolio evaluation."""
    if analyzer is None:
        from tradingagents.analysis.portfolio_analyzer import PortfolioAnalyzer

        analyzer = PortfolioAnalyzer()
    md_content = analyzer.format_markdown_report(results)
    md = _markdown()
    body_html = md.render(md_content)
    s = results.get("summary", {})
    evaluated_at = s.get("evaluated_at", datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    total_wealth = s.get("total_portfolio_wealth", 0.0)
    pnl = s.get("total_unrealized_pnl", 0.0)
    pnl_pct = s.get("total_pnl_percent", 0.0)
    tone = "up" if pnl >= 0 else "down"
    rating_label = f"{'+' if pnl_pct >= 0 else ''}{pnl_pct:.2f}% P&L"

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Indian Stock Portfolio Health Report: TradingAgents</title>
<style>{_CSS}</style>
</head>
<body>
<div class="page" id="top">
<header class="masthead">
<a class="logo" href="{_COMPANY}" rel="noopener" aria-label="Tauric Research">{_LOGO}</a>
<h1><span class="ticker">Portfolio Health</span> <span class="rating {tone}">{escape(rating_label)}</span></h1>
<p class="date">Evaluation of {escape(evaluated_at)}</p>
<dl class="run">
  <div class="detail"><dt>Total Wealth</dt><dd><span class="field">₹{total_wealth:,.2f}</span></dd></div>
  <div class="detail"><dt>Unrealized P&L</dt><dd><span class="field">₹{pnl:,.2f}</span></dd></div>
  <div class="detail"><dt>Concentration (HHI)</dt><dd><span class="field">{s.get("hhi_index", 0)} ({escape(str(s.get("skew_status", "N/A")))})</span></dd></div>
</dl>
</header>
<main>
{body_html}
</main>
<footer class="credit"><a href="{_PROJECT}" rel="noopener">TradingAgents</a> powered by <a class="brand" href="{_ORG}" rel="noopener">Tauric Research</a></footer>
</div>
</body>
</html>"""


class WebLogCallbackHandler(BaseCallbackHandler):
    """Callback handler routing LangChain model and tool activity to terminal and Web UI."""

    def on_llm_start(self, serialized: dict[str, Any], prompts: list[str], **kwargs: Any) -> None:
        name = serialized.get("name") or "LLM"
        GLOBAL_STATE.add_message("LLM", f"Generating inference ({name})...", "system")

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: list[list[Any]], **kwargs: Any
    ) -> None:
        name = serialized.get("name") or "LLM"
        GLOBAL_STATE.add_message("LLM", f"Generating response ({name})...", "system")

    def on_tool_start(self, serialized: dict[str, Any], input_str: str, **kwargs: Any) -> None:
        name = serialized.get("name") or "tool"
        clean = input_str.strip().replace("\n", " ")
        if len(clean) > 130:
            clean = clean[:127] + "..."
        GLOBAL_STATE.add_message("TOOL", f"{name}({clean})", "tool")

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        clean = str(output).strip().replace("\n", " ")
        if len(clean) > 130:
            clean = clean[:127] + "..."
        GLOBAL_STATE.add_message("TOOL_OUT", f"{clean}", "tool")

    def on_tool_error(self, error: BaseException, **kwargs: Any) -> None:
        GLOBAL_STATE.add_message("TOOL_ERR", f"{error}", "error")


class AnalysisState:
    """Thread-safe state store for active and completed runs."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.log_file_path: Path | None = None
        self.reset()

    def reset(self) -> None:
        with self.lock:
            self.status: str = "idle"  # idle, running, completed, error
            self.error_message: str | None = None
            self.ticker: str = ""
            self.trade_date: str = ""
            self.host_mode: str = "colab"
            self.messages: list[dict[str, Any]] = []
            self.agent_statuses: dict[str, str] = {
                "market": "pending",
                "news": "pending",
                "fundamentals": "pending",
                "social": "pending",
                "researcher": "pending",
                "trader": "pending",
                "risk_mgmt": "pending",
                "portfolio_manager": "pending",
            }
            self.report_html: str | None = None
            self.report_md: str | None = None
            self.final_decision: str | None = None
            self.generation_time: str | None = None
            self.final_state: dict[str, Any] | None = None
            self.portfolio_html: str | None = None
            self.portfolio_results: dict[str, Any] | None = None

    def add_message(self, sender: str, content: str, msg_type: str = "message") -> None:
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        entry = {
            "id": len(self.messages),
            "timestamp": timestamp,
            "sender": sender,
            "content": content,
            "type": msg_type,
        }
        with self.lock:
            self.messages.append(entry)

        # 1. Real-time colored terminal logging with immediate flush
        tag_color = {
            "system": "\033[96m",  # cyan
            "tool": "\033[93m",  # yellow
            "error": "\033[91m",  # red
            "success": "\033[92m",  # green
        }.get(msg_type, "\033[94m")  # blue
        reset = "\033[0m"

        try:
            print(f"[{timestamp}] {tag_color}[{sender}]{reset} {content}", flush=True)
        except Exception:
            with contextlib.suppress(Exception):
                print(f"[{timestamp}] [{sender}] {content}", flush=True)

        # 2. Append directly to active run log file
        if self.log_file_path:
            with (
                contextlib.suppress(Exception),
                open(self.log_file_path, "a", encoding="utf-8") as f,
            ):
                f.write(f"[{timestamp}] [{sender}] [{msg_type.upper()}] {content}\n")

    def update_agent(self, agent_key: str, status: str) -> None:
        with self.lock:
            self.agent_statuses[agent_key] = status

    def get_snapshot(self, offset: int = 0) -> dict[str, Any]:
        with self.lock:
            return {
                "status": self.status,
                "error_message": self.error_message,
                "ticker": self.ticker,
                "trade_date": self.trade_date,
                "host_mode": self.host_mode,
                "log_file": str(self.log_file_path) if self.log_file_path else "",
                "agent_statuses": dict(self.agent_statuses),
                "new_messages": self.messages[offset:],
                "total_messages": len(self.messages),
                "has_report": bool(self.report_html),
                "final_decision": self.final_decision,
                "generation_time": self.generation_time,
                "equity_quote": (self.final_state or {}).get("equity_quote"),
            }


GLOBAL_STATE = AnalysisState()


def _market_ticker(ticker: str, market: str | None, asset_type: str) -> str:
    if (
        market == "india"
        and asset_type == AssetType.STOCK
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9&-]*", ticker)
    ):
        return f"{ticker.upper()}{INDIA_STOCK_SUFFIX}"
    return ticker


def _run_pipeline_worker(params: dict[str, Any]) -> None:
    """Execute the TradingAgents graph in a background thread with live terminal & file logging."""
    try:
        ticker = params["ticker"]
        trade_date = params["date"] or datetime.date.today().isoformat()
        host_mode = params["host"]
        asset_type = params["asset_type"]
        analysts = params["analysts"]
        depth = params["depth"]

        with GLOBAL_STATE.lock:
            GLOBAL_STATE.ticker = ticker
            GLOBAL_STATE.trade_date = trade_date
            GLOBAL_STATE.host_mode = host_mode
            GLOBAL_STATE.log_file_path = None
            GLOBAL_STATE.messages.clear()
            GLOBAL_STATE.error_message = None
            GLOBAL_STATE.report_html = None
            GLOBAL_STATE.report_md = None
            GLOBAL_STATE.final_decision = None
            GLOBAL_STATE.final_state = None
            GLOBAL_STATE.generation_time = None
            for key in GLOBAL_STATE.agent_statuses:
                GLOBAL_STATE.agent_statuses[key] = "in_progress" if key in analysts else "pending"

        if asset_type in ("auto", "", "detect"):
            from cli.prompts import detect_asset_type

            detected = detect_asset_type(ticker)
            asset_type = detected.value

        resolved_ticker = _market_ticker(ticker, params.get("market"), asset_type)
        if resolved_ticker != ticker:
            ticker = resolved_ticker
            with GLOBAL_STATE.lock:
                GLOBAL_STATE.ticker = ticker

        # Dedicated log file
        log_dir = Path.home() / ".tradingagents" / "logs" / "web_runs"
        log_dir.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^\w\-]", "_", ticker)
        log_file = (
            log_dir / f"run_{safe_name}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        )
        log_file.touch(exist_ok=True)

        with GLOBAL_STATE.lock:
            GLOBAL_STATE.log_file_path = log_file

        print("\n" + "=" * 70, flush=True)
        print(
            f"🚀 [TRADEX RUN STARTED] Ticker: {ticker} [{asset_type.upper()}] | Date: {trade_date} | Host: {host_mode.upper()}",
            flush=True,
        )
        print(f"📝 Live Run Log File: {log_file}", flush=True)
        print("=" * 70 + "\n", flush=True)

        GLOBAL_STATE.add_message(
            "System",
            f"Starting 12-agent multi-agent analysis for {ticker} [Mode: {asset_type.upper()}] ({trade_date})...",
            "system",
        )
        GLOBAL_STATE.add_message("Log", f"Live run log active at: {log_file}", "system")
        start_time = time.time()

        config = dashboard_llm_config(host_mode)
        config["max_debate_rounds"] = depth
        config["max_risk_discuss_rounds"] = depth

        GLOBAL_STATE.add_message(
            "Config",
            f"Configured {host_mode.upper()} host: Deep={config.get('deep_think_llm')} via {config.get('deep_think_provider') or config.get('llm_provider')}, Quick={config.get('quick_think_llm')} via {config.get('quick_think_provider') or config.get('llm_provider')}",
            "system",
        )

        callback_handler = WebLogCallbackHandler()

        if asset_type == "ipo":
            if is_historical(trade_date):
                raise ValueError(
                    "IPO analysis uses current disclosures and listing data. Select today's date."
                )
            GLOBAL_STATE.add_message(
                "System",
                f"Starting optimized 3-agent IPO Investment Committee for {ticker} (Colab OLLAMA_NUM_PARALLEL=4)...",
                "system",
            )
            from tradingagents.dataflows.vendors.ipo_vendor import run_fast_ipo_committee

            GLOBAL_STATE.update_agent("market", "in_progress")
            GLOBAL_STATE.update_agent("fundamentals", "in_progress")
            GLOBAL_STATE.update_agent("researcher", "in_progress")

            committee_result = run_fast_ipo_committee(
                ticker,
                config=config,
                callback_handler=callback_handler,
                message_callback=GLOBAL_STATE.add_message,
            )

            for k in GLOBAL_STATE.agent_statuses:
                GLOBAL_STATE.update_agent(k, "completed")

            decision = committee_result.get("verdict", "No decision reached")
            duration = time.time() - start_time
            gen_time = format_duration(duration)

            GLOBAL_STATE.add_message(
                "Pipeline",
                f"IPO Committee Completed in {gen_time}! Final Action Verdict: {decision}",
                "success",
            )
            with GLOBAL_STATE.lock:
                GLOBAL_STATE.final_decision = decision
                GLOBAL_STATE.generation_time = gen_time
                GLOBAL_STATE.report_html = committee_result.get("report_html")
                GLOBAL_STATE.report_md = committee_result.get("report_md")
                GLOBAL_STATE.final_state = committee_result
                GLOBAL_STATE.status = "completed"
            return

        graph = TradingAgentsGraph(
            selected_analysts=analysts,
            config=config,
            callbacks=[callback_handler],
            debug=True,
        )

        GLOBAL_STATE.add_message(
            "Pipeline",
            f"Phase I: Analyst Team ({', '.join(analysts)}) starting investigations...",
            "system",
        )

        init_agent_state = graph.create_run_state(ticker, trade_date, asset_type, None)
        args = graph.propagator.get_graph_args(callbacks=[callback_handler])

        final_state = None
        processed_msg_ids = set()

        try:
            for messages, chunk in graph.stream_run(
                graph.checkpoint_input(init_agent_state), **args
            ):
                for message in messages:
                    msg_id = getattr(message, "id", None)
                    if msg_id and msg_id in processed_msg_ids:
                        continue
                    if msg_id:
                        processed_msg_ids.add(msg_id)

                    msg_type, content = classify_message_type(message)
                    if content and content.strip():
                        sender = getattr(message, "name", None) or msg_type
                        text = content.strip()
                        preview = text[:800] + "..." if len(text) > 800 else text
                        GLOBAL_STATE.add_message(str(sender).upper(), preview, "message")

                if chunk and isinstance(chunk, dict):
                    final_state = chunk
                    if (
                        chunk.get("market_report")
                        and GLOBAL_STATE.agent_statuses.get("market") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("market", "completed")
                        GLOBAL_STATE.add_message(
                            "MARKET", "Market Analyst filed report.", "success"
                        )
                    if (
                        chunk.get("news_report")
                        and GLOBAL_STATE.agent_statuses.get("news") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("news", "completed")
                        GLOBAL_STATE.add_message("NEWS", "News Analyst filed report.", "success")
                    if (
                        chunk.get("fundamentals_report")
                        and GLOBAL_STATE.agent_statuses.get("fundamentals") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("fundamentals", "completed")
                        GLOBAL_STATE.add_message(
                            "FUNDAMENTALS", "Fundamentals Analyst filed report.", "success"
                        )
                    if (
                        chunk.get("sentiment_report")
                        and GLOBAL_STATE.agent_statuses.get("social") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("social", "completed")
                        GLOBAL_STATE.add_message(
                            "SENTIMENT", "Sentiment Analyst filed report.", "success"
                        )

                    if chunk.get("investment_debate_state"):
                        debate_state = chunk["investment_debate_state"]
                        bull = debate_state.get("bull_history", "").strip()
                        bear = debate_state.get("bear_history", "").strip()
                        if bull or bear:
                            GLOBAL_STATE.update_agent("researcher", "in_progress")
                            if bull:
                                GLOBAL_STATE.add_message(
                                    "BULL", "Bull Researcher argument submitted.", "message"
                                )
                            if bear:
                                GLOBAL_STATE.add_message(
                                    "BEAR", "Bear Researcher counter-argument submitted.", "message"
                                )

                    if (
                        chunk.get("investment_plan")
                        and str(chunk.get("investment_plan")).strip()
                        and GLOBAL_STATE.agent_statuses.get("researcher") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("researcher", "completed")
                        GLOBAL_STATE.add_message(
                            "RESEARCH MGR",
                            "Phase II Complete: Research Manager finalized plan.",
                            "success",
                        )
                        GLOBAL_STATE.update_agent("trader", "in_progress")
                        GLOBAL_STATE.add_message(
                            "Pipeline", "Phase III: Trader formulating proposal...", "system"
                        )

                    if (
                        chunk.get("trader_investment_plan")
                        and str(chunk.get("trader_investment_plan")).strip()
                        and GLOBAL_STATE.agent_statuses.get("trader") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("trader", "completed")
                        GLOBAL_STATE.add_message(
                            "TRADER",
                            "Phase III Complete: Trader submitted execution plan.",
                            "success",
                        )
                        GLOBAL_STATE.update_agent("risk_mgmt", "in_progress")
                        GLOBAL_STATE.add_message(
                            "Pipeline",
                            "Phase IV: Risk Management committee deliberating...",
                            "system",
                        )

                    if (
                        chunk.get("risk_debate_state")
                        and GLOBAL_STATE.agent_statuses.get("trader") == "completed"
                        and GLOBAL_STATE.agent_statuses.get("risk_mgmt") != "completed"
                    ):
                        risk_state = chunk["risk_debate_state"]
                        has_content = any(
                            bool(str(risk_state.get(k, "")).strip())
                            for k in (
                                "aggressive_history",
                                "conservative_history",
                                "neutral_history",
                                "history",
                            )
                        )
                        if has_content:
                            GLOBAL_STATE.update_agent("risk_mgmt", "completed")
                            GLOBAL_STATE.add_message(
                                "RISK",
                                "Phase IV Complete: Risk Management committee concluded.",
                                "success",
                            )
                            GLOBAL_STATE.update_agent("portfolio_manager", "in_progress")
                            GLOBAL_STATE.add_message(
                                "Pipeline",
                                "Phase V: Portfolio Manager rendering final trade decision...",
                                "system",
                            )

                    if (
                        chunk.get("final_trade_decision")
                        and str(chunk.get("final_trade_decision")).strip()
                        and GLOBAL_STATE.agent_statuses.get("portfolio_manager") != "completed"
                    ):
                        GLOBAL_STATE.update_agent("portfolio_manager", "completed")
                        GLOBAL_STATE.add_message(
                            "PORTFOLIO MGR",
                            "Phase V Complete: Portfolio Manager rendered final decision.",
                            "success",
                        )

        except Exception as stream_err:
            GLOBAL_STATE.add_message(
                "System",
                f"Stream notice: {stream_err}. Ensuring complete state via graph propagation...",
                "system",
            )

        if not final_state or not final_state.get("final_trade_decision"):
            if (
                final_state
                and isinstance(final_state, dict)
                and final_state.get("risk_debate_state")
                and final_state.get("trader_investment_plan")
            ):
                GLOBAL_STATE.add_message(
                    "System",
                    "Synthesizing final trade decision directly from accumulated debate state...",
                    "system",
                )
                try:
                    from tradingagents.agents.managers.portfolio_manager import (
                        create_portfolio_manager,
                    )

                    pm_node = create_portfolio_manager(graph.deep_thinking_llm)
                    pm_output = pm_node(final_state)
                    final_state.update(pm_output)
                except Exception as pm_err:
                    GLOBAL_STATE.add_message(
                        "System",
                        f"Direct PM synthesis notice: {pm_err}. Falling back to graph propagation...",
                        "system",
                    )
                    final_state, signal = graph.propagate(ticker, trade_date, asset_type)
            else:
                GLOBAL_STATE.add_message(
                    "System", "Running graph propagation to complete final decisions...", "system"
                )
                final_state, signal = graph.propagate(ticker, trade_date, asset_type)

        # Mark all agents completed
        for k in GLOBAL_STATE.agent_statuses:
            GLOBAL_STATE.update_agent(k, "completed")

        # Extract final trade decision
        decision = final_state.get("final_trade_decision") or "No decision reached"
        rating = "Hold"
        for line in decision.split("\n"):
            if "Rating" in line or "Decision" in line:
                rating = line.strip()
                break

        if quote := completion_quote(ticker, asset_type, trade_date):
            final_state["equity_quote"] = quote

        # Track execution duration and record report generation time
        duration = time.time() - start_time
        gen_time = format_duration(duration)
        if isinstance(final_state, dict):
            final_state["report_generation_time"] = gen_time

        # Generate HTML report
        settings = graph.run_settings()
        html_report = build_html_report(final_state, ticker, settings)

        # Save to disk report directory
        reports_dir = Path.home() / ".tradingagents" / "logs" / "reports"
        save_folder = reports_dir / f"{ticker}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        md_file = write_report_tree(final_state, ticker, save_folder, settings=settings, html=True)

        md_content = md_file.read_text(encoding="utf-8") if md_file.exists() else ""

        GLOBAL_STATE.add_message(
            "System",
            f"Analysis completed in {gen_time}! Final Decision: {rating}. Report saved to {save_folder.name}",
            "success",
        )
        with GLOBAL_STATE.lock:
            GLOBAL_STATE.final_decision = rating
            GLOBAL_STATE.generation_time = gen_time
            GLOBAL_STATE.report_html = html_report
            GLOBAL_STATE.report_md = md_content
            GLOBAL_STATE.final_state = final_state
            GLOBAL_STATE.status = "completed"

    except Exception as exc:
        GLOBAL_STATE.add_message("System", f"Analysis failed: {exc}", "error")
        with GLOBAL_STATE.lock:
            GLOBAL_STATE.error_message = str(exc)
            GLOBAL_STATE.status = "error"


def _validate_analysis_request(params: Any, *, ipo: bool) -> dict[str, Any]:
    if not isinstance(params, dict):
        raise ValueError("Expected a JSON object.")

    ticker = (params.get("symbol") or params.get("ticker")) if ipo else params.get("ticker")
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError("Provide a nonempty symbol or ticker." if ipo else "Provide a ticker.")
    if any(char in ticker for char in "/\\:\r\n\x00"):
        raise ValueError("Ticker contains an unsupported character.")

    date = params.get("date") or ""
    if "date" in params and not isinstance(params["date"], str):
        raise ValueError("Date must be a string in YYYY-MM-DD format.")
    if date:
        _validate_trade_date(date)

    host = params.get("host", "colab")
    if not isinstance(host, str) or host.strip().lower() not in {"local", "colab"}:
        raise ValueError("Host must be local or colab.")

    asset_type = "ipo" if ipo else params.get("asset_type", "auto")
    if not isinstance(asset_type, str) or asset_type.strip().lower() not in {
        "",
        "auto",
        "detect",
        *AssetType,
    }:
        raise ValueError("Unsupported asset type.")
    asset_type = asset_type.strip().lower()
    market = params.get("market")
    if market is not None:
        if not isinstance(market, str) or market not in MARKETS:
            raise ValueError("Market must be india or global.")
        market_config = MARKETS[market]
        if not ipo and "asset_type" not in params:
            asset_type = market_config["default_asset_type"]
        if asset_type not in market_config["options"]:
            raise ValueError("Asset type is unavailable for the selected market.")

    analysts = params.get("analysts", ["market", "news", "fundamentals"])
    if isinstance(analysts, str):
        analysts = [name.strip() for name in analysts.split(",") if name.strip()]
    if not isinstance(analysts, list) or any(name not in tuple(AnalystType) for name in analysts):
        raise ValueError("Analysts must be a list or comma-separated string of supported names.")

    depth = params.get("depth", 1)
    if isinstance(depth, str) and depth.strip().isascii() and depth.strip().isdecimal():
        depth = int(depth)
    if type(depth) is not int or depth < 1:
        raise ValueError("Depth must be a positive integer.")

    return {
        "ticker": _market_ticker(ticker.strip(), market, asset_type),
        "date": date,
        "host": host.strip().lower(),
        "asset_type": asset_type,
        "market": market,
        "analysts": analysts,
        "depth": depth,
    }


class WebDashboardHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the interactive dashboard and REST API."""

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default stderr HTTP request logging for cleaner CLI experience."""
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        payload = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(payload)

    def _send_html(self, html: str, status: int = 200) -> None:
        payload = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            self._send_html(DASHBOARD_HTML)
        elif path == "/api/status":
            query = parse_qs(parsed.query)
            offset = int(query.get("offset", ["0"])[0])
            self._send_json(GLOBAL_STATE.get_snapshot(offset=offset))
        elif path == "/api/report":
            with GLOBAL_STATE.lock:
                html = GLOBAL_STATE.report_html
            if html:
                self._send_html(html)
            else:
                self._send_html(
                    "<h3>No report has been generated yet. Please run an analysis first.</h3>",
                    status=HTTPStatus.NOT_FOUND,
                )
        elif path == "/api/report/download":
            query = parse_qs(parsed.query)
            fmt = query.get("format", ["html"])[0].lower()
            with GLOBAL_STATE.lock:
                html = GLOBAL_STATE.report_html
                md = GLOBAL_STATE.report_md
                ticker = GLOBAL_STATE.ticker or "analysis"
                date_str = GLOBAL_STATE.trade_date or datetime.date.today().isoformat()

            if fmt == "md":
                if not md:
                    self.send_error(HTTPStatus.NOT_FOUND, "No markdown report generated yet.")
                    return
                filename = f"TradingAgents_Report_{ticker}_{date_str}.md"
                payload = md.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/markdown; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(payload)
            else:
                if not html:
                    self.send_error(HTTPStatus.NOT_FOUND, "No HTML report generated yet.")
                    return
                filename = f"TradingAgents_Report_{ticker}_{date_str}.html"
                payload = html.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(payload)

        elif path == "/api/reports/list":
            reports_dir = Path.home() / ".tradingagents" / "logs" / "reports"
            items = []
            if reports_dir.exists():
                for d in sorted(
                    reports_dir.iterdir(),
                    key=lambda p: p.stat().st_mtime if p.is_dir() else 0,
                    reverse=True,
                ):
                    if d.is_dir():
                        has_html = (d / "complete_report.html").exists()
                        has_md = (d / "complete_report.md").exists()
                        name_parts = d.name.rsplit("_", 2)
                        ticker = name_parts[0] if name_parts else d.name
                        ts = datetime.datetime.fromtimestamp(d.stat().st_mtime).strftime(
                            "%Y-%m-%d %H:%M"
                        )
                        items.append(
                            {
                                "folder": d.name,
                                "ticker": ticker,
                                "timestamp": ts,
                                "has_html": has_html,
                                "has_md": has_md,
                            }
                        )
            self._send_json(items[:50])

        elif path == "/api/reports/saved":
            query = parse_qs(parsed.query)
            folder = query.get("folder", [""])[0].strip()
            fmt = query.get("format", ["html"])[0].lower()
            is_download = query.get("download", ["0"])[0] == "1"

            safe_folder = Path(folder).name
            file_name = "complete_report.html" if fmt == "html" else "complete_report.md"
            file_path = (
                Path.home() / ".tradingagents" / "logs" / "reports" / safe_folder / file_name
            )

            if not file_path.exists() or not file_path.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Saved report not found")
                return

            content = file_path.read_bytes()
            c_type = "text/html; charset=utf-8" if fmt == "html" else "text/markdown; charset=utf-8"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", c_type)
            if is_download:
                dl_name = f"TradingAgents_Report_{safe_folder}.{fmt}"
                self.send_header("Content-Disposition", f'attachment; filename="{dl_name}"')
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(content)

        elif path == "/api/mf/search":
            query = parse_qs(parsed.query)
            q = query.get("q", [""])[0].strip()
            if not q:
                self._send_json([])
                return
            try:
                from tradingagents.dataflows.vendors.amfi_mf import search_mutual_fund

                results = search_mutual_fund(q, limit=8)
                self._send_json(results)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        elif path == "/api/mf/details":
            query = parse_qs(parsed.query)
            code = query.get("code", [""])[0].strip()
            if not code:
                self._send_json(
                    {"error": "Missing 'code' parameter"}, status=HTTPStatus.BAD_REQUEST
                )
                return
            try:
                from tradingagents.dataflows.vendors.amfi_mf import get_mutual_fund_details

                details = get_mutual_fund_details(code)
                # Dual compatibility: provide both flat and nested schemas
                if isinstance(details, dict):
                    if "current_nav" not in details and "latest_nav" in details:
                        details["current_nav"] = details["latest_nav"]
                    if "latest_nav" not in details and "current_nav" in details:
                        details["latest_nav"] = details["current_nav"]
                    if "last_updated" not in details and "nav_date" in details:
                        details["last_updated"] = details["nav_date"]
                    if "nav_date" not in details and "last_updated" in details:
                        details["nav_date"] = details["last_updated"]
                    if "returns" not in details and "returns_cagr" in details:
                        details["returns"] = details["returns_cagr"]
                    if "returns_cagr" not in details and "returns" in details:
                        details["returns_cagr"] = details["returns"]

                    existing_meta = details.get("meta")
                    if isinstance(existing_meta, dict):
                        if "scheme_name" not in details and "scheme_name" in existing_meta:
                            details["scheme_name"] = existing_meta["scheme_name"]
                        if "fund_house" not in details and "fund_house" in existing_meta:
                            details["fund_house"] = existing_meta["fund_house"]
                        if "category" not in details and "scheme_category" in existing_meta:
                            details["category"] = existing_meta["scheme_category"]
                    else:
                        details["meta"] = {
                            "scheme_name": details.get("scheme_name"),
                            "scheme_category": details.get("category"),
                            "fund_house": details.get("fund_house"),
                            "scheme_type": details.get("scheme_type"),
                            "isin_growth": details.get("isin_growth"),
                            "plan_type": details.get("plan_type"),
                            "expense_ratio": details.get("expense_ratio"),
                            "exit_load": details.get("exit_load"),
                            "track_record_years": details.get("track_record_years"),
                        }
                print(
                    f"📊 [API /api/mf/details] Code='{code}' -> NAV=₹{details.get('latest_nav')} ({details.get('scheme_name')})",
                    flush=True,
                )
                self._send_json(details)
            except Exception as exc:
                print(f"❌ [API /api/mf/details ERROR] Code='{code}': {exc}", flush=True)
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        elif path == "/api/equity/quote":
            ticker = parse_qs(parsed.query).get("ticker", [""])[0]
            try:
                quote = equity_quote(ticker)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            else:
                self._send_json(quote)

        elif path == "/api/etf/details":
            query = parse_qs(parsed.query)
            ticker = query.get("ticker", [""])[0].strip()
            if not ticker:
                self._send_json(
                    {"error": "Missing 'ticker' parameter"}, status=HTTPStatus.BAD_REQUEST
                )
                return
            try:
                from tradingagents.dataflows.vendors.etf_vendor import get_etf_details

                details = get_etf_details(ticker)
                print(
                    f"📊 [API /api/etf/details] Ticker='{ticker}' -> Price=₹{details.get('current_price')} (Turnover=₹{details.get('turnover_cr')} Cr, Peers={len(details.get('peers', []))})",
                    flush=True,
                )
                self._send_json(details)
            except Exception as exc:
                print(f"❌ [API /api/etf/details ERROR] Ticker='{ticker}': {exc}", flush=True)
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        elif path == "/api/ipo/directory":
            try:
                from tradingagents.dataflows.vendors.ipo_vendor import get_active_ipos

                ipos = get_active_ipos()
                self._send_json(ipos)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        elif path == "/api/ipo/details":
            query = parse_qs(parsed.query)
            symbol = (
                query.get("symbol", [""])[0].strip()
                or query.get("ticker", [""])[0].strip()
                or query.get("code", [""])[0].strip()
                or query.get("q", [""])[0].strip()
                or "JPL"
            )
            try:
                from tradingagents.dataflows.vendors.ipo_vendor import get_ipo_details

                details = get_ipo_details(symbol)
                print(
                    f"🚀 [API /api/ipo/details] Symbol='{symbol}' -> Name='{details.get('name')}', GMP=₹{details.get('gmp')}, Verdict='{details.get('action_verdict')}'",
                    flush=True,
                )
                self._send_json(details)
            except Exception as exc:
                print(f"❌ [API /api/ipo/details ERROR] Symbol='{symbol}': {exc}", flush=True)
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

        elif path == "/api/portfolio/download":
            with GLOBAL_STATE.lock:
                p_html = GLOBAL_STATE.portfolio_html
            if not p_html:
                self.send_error(HTTPStatus.NOT_FOUND, "No portfolio report generated yet.")
                return
            date_str = datetime.date.today().isoformat()
            filename = f"TradingAgents_Portfolio_Report_{date_str}.html"
            payload = p_html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(payload)

        elif path == "/api/log":
            with GLOBAL_STATE.lock:
                lpath = GLOBAL_STATE.log_file_path
            if not lpath or not Path(lpath).exists():
                self.send_error(HTTPStatus.NOT_FOUND, "No active log file found.")
                return
            log_content = Path(lpath).read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(log_content)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(log_content)

        elif path == "/api/config":
            self._send_json(
                {
                    "colab_url": os.environ.get("COLAB_LLM_URL", ""),
                    "local_url": os.environ.get("LOCAL_LLM_URL")
                    or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
                    "quick_colab": os.environ.get("COLAB_QUICK_THINK_LLM", "qwen3:8b"),
                    "deep_colab": os.environ.get("COLAB_DEEP_THINK_LLM", "deepseek-r1:14b"),
                    "quick_local": os.environ.get("LOCAL_QUICK_THINK_LLM", "qwen2.5-coder:1.5b"),
                    "deep_local": os.environ.get("LOCAL_DEEP_THINK_LLM", "qwen2.5-coder:7b"),
                }
            )
        else:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def _start_analysis(self, *, ipo: bool) -> None:
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0:
                raise ValueError("Provide a JSON request body.")
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("Incomplete request body.")
            params = _validate_analysis_request(json.loads(body.decode("utf-8")), ipo=ipo)
        except (UnicodeError, ValueError) as exc:
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return

        with GLOBAL_STATE.lock:
            busy = GLOBAL_STATE.status == "running"
            if not busy:
                previous_status = GLOBAL_STATE.status
                GLOBAL_STATE.status = "running"
        if busy:
            self._send_json(
                {"error": "An analysis run is already in progress."},
                status=HTTPStatus.CONFLICT,
            )
            return

        try:
            worker = threading.Thread(target=_run_pipeline_worker, args=(params,), daemon=True)
            worker.start()
        except (RuntimeError, OSError):
            with GLOBAL_STATE.lock:
                GLOBAL_STATE.status = previous_status
            self._send_json(
                {"error": "Could not start the analysis worker."},
                status=HTTPStatus.INTERNAL_SERVER_ERROR,
            )
            return

        message = (
            f"IPO analysis started for {params['ticker']}."
            if ipo
            else "Analysis started successfully."
        )
        self._send_json({"message": message})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in {"/api/run", "/api/ipo/analyze"}:
            self._start_analysis(ipo=parsed.path == "/api/ipo/analyze")

        elif parsed.path == "/api/portfolio/analyze":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception:
                data = {}

            holdings = data.get("holdings", [])
            cash = float(data.get("cash", 0.0))
            if not holdings:
                self._send_json({"error": "No holdings provided."}, status=HTTPStatus.BAD_REQUEST)
                return

            try:
                from dataclasses import asdict

                from tradingagents.analysis.portfolio_analyzer import PortfolioAnalyzer

                analyzer = PortfolioAnalyzer(cash=cash)
                results = analyzer.evaluate_portfolio(holdings)
                p_html = render_portfolio_html_report(results, analyzer)

                with GLOBAL_STATE.lock:
                    GLOBAL_STATE.portfolio_html = p_html
                    GLOBAL_STATE.portfolio_results = results

                resp = {
                    "summary": results["summary"],
                    "holdings": [asdict(h) for h in results["holdings"]],
                    "sector_distribution": results["sector_distribution"],
                    "best_performers": [asdict(b) for b in results["best_performers"]],
                    "worst_performers": [asdict(w) for w in results["worst_performers"]],
                    "html_report": p_html,
                }
                self._send_json(resp)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
        else:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def run_web_server(host: str = "127.0.0.1", port: int = 8080, open_browser: bool = True) -> None:
    """Start the interactive TradingAgents web dashboard server."""
    server = ThreadingHTTPServer((host, port), WebDashboardHandler)
    url = f"http://{host}:{port}"
    print("\n============================================================")
    print(f"🚀 Tradex Agent Web Dashboard is running at: {url}")
    print("Multi-Asset Intelligence: Equities, Mutual Funds, ETFs, and Portfolio Audit")
    print("Full uncropped live terminal, styled HTML reports & one-click downloads!")
    print("============================================================\n")

    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping web dashboard server...")
        server.shutdown()


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Tradex Agent Web Dashboard</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
    nav [hidden] { display: none; }
    body { font-family: 'Inter', sans-serif; }
    .mono { font-family: 'JetBrains Mono', monospace; }
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: rgba(0,0,0,0.1); }
    ::-webkit-scrollbar-thumb { background: rgba(100,116,139,0.5); border-radius: 3px; }
  </style>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen flex flex-col">

  <!-- Top Global Navigation Bar -->
  <header class="border-b border-slate-800 bg-slate-900/90 backdrop-blur sticky top-0 z-50 px-6 py-3.5 flex flex-wrap items-center justify-between gap-4">
    <div class="flex items-center space-x-3">
      <div class="h-10 w-10 rounded-xl bg-gradient-to-tr from-emerald-600 to-teal-400 flex items-center justify-center text-white shadow-lg shadow-emerald-500/20 font-bold text-xl">
        <i class="fa-solid fa-chart-line"></i>
      </div>
      <div>
        <h1 class="text-lg font-bold tracking-tight text-white flex items-center gap-2">
          Tradex Agent <span class="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 font-medium">v0.6.0 Live</span>
        </h1>
        <p class="text-[11px] text-slate-400">Institutional Multi-Asset Financial Intelligence</p>
      </div>
    </div>

    <!-- Navigation Bar Use Case Tabs -->
    <nav aria-label="Dashboard" class="flex flex-wrap items-center gap-1 bg-slate-950/80 p-1 rounded-xl border border-slate-800 text-xs">
      <label for="market-select" class="sr-only">Market</label>
      <select id="market-select" onchange="selectMarket(this.value)" class="rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs font-semibold text-slate-200 border border-slate-700 focus:outline-none focus:border-emerald-500">
        <option value="india">India</option>
        <option value="global">Global</option>
      </select>
      <button id="nav-btn-ticker" onclick="switchNav('ticker')" class="px-3.5 py-1.5 rounded-lg font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-1.5 transition">
        <i class="fa-solid fa-arrow-trend-up"></i> Ticker Analysis
      </button>
      <button id="nav-btn-mf" onclick="switchNav('mf')" class="px-3.5 py-1.5 rounded-lg font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-1.5 transition">
        <i class="fa-solid fa-coins"></i> Mutual Funds
      </button>
      <button id="nav-btn-etf" onclick="switchNav('etf')" class="px-3.5 py-1.5 rounded-lg font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-1.5 transition">
        <i class="fa-solid fa-layer-group"></i> ETF Screener
      </button>
      <button id="nav-btn-ipo" onclick="switchNav('ipo')" class="px-3.5 py-1.5 rounded-lg font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-1.5 transition">
        <i class="fa-solid fa-rocket text-purple-400"></i> IPO Intelligence
      </button>
      <button id="nav-btn-portfolio" onclick="switchNav('portfolio')" class="px-3.5 py-1.5 rounded-lg font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-1.5 transition">
        <i class="fa-solid fa-briefcase"></i> Portfolio Audit
      </button>
    </nav>

    <!-- Right Actions & LLM Host Status -->
    <div class="flex items-center space-x-3">
      <button onclick="openSavedReportsModal()" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold flex items-center gap-1.5 border border-slate-700 shadow transition">
        <i class="fa-solid fa-folder-open text-amber-400"></i> Saved Reports
      </button>

      <div id="host-indicator" class="flex items-center space-x-2 px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs">
        <span class="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse"></span>
        <span class="text-slate-300 font-medium" id="current-host-display">Google Colab Hosted</span>
      </div>
    </div>
  </header>

  <!-- ========================================== -->
  <!-- 1. VIEW: EQUITIES TICKER ANALYSIS          -->
  <!-- ========================================== -->
  <main id="view-ticker" class="view-panel flex-1 max-w-7xl w-full mx-auto p-6 grid grid-cols-1 lg:grid-cols-12 gap-6">

    <!-- Left Controls Panel (4 Cols) -->
    <div class="lg:col-span-4 space-y-6">
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl space-y-5">
        <h2 class="text-sm font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
          <i class="fa-solid fa-sliders text-emerald-400"></i> Analysis Parameters
        </h2>

        <!-- Ticker Input & Presets -->
        <div>
          <label for="ticker-input" class="block text-xs font-medium text-slate-300 mb-1.5">Ticker / Asset Symbol / Scheme</label>
          <div class="relative">
            <input type="text" id="ticker-input" aria-describedby="market-hint" onchange="synchronizeMarket()" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2.5 text-sm text-white font-medium focus:border-emerald-500 focus:outline-none transition uppercase">
          </div>
          <p id="market-hint" class="mt-2 text-[11px] text-slate-400" aria-live="polite"></p>
          <div id="ticker-presets-container" class="flex flex-wrap gap-1.5 mt-2"></div>
        </div>

        <!-- Asset Class Mode -->
        <div>
          <label for="asset-type-select" class="block text-xs font-medium text-slate-300 mb-1.5">Asset Class Mode</label>
          <select id="asset-type-select" onchange="updateAssetPresets()" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none"></select>
        </div>

        <!-- LLM Host Switcher -->
        <div>
          <label class="block text-xs font-medium text-slate-300 mb-1.5">Inference Host Environment</label>
          <div class="grid grid-cols-2 gap-2">
            <button id="host-btn-colab" onclick="selectHost('colab')" class="px-3 py-2 rounded-xl border border-emerald-500 bg-emerald-500/10 text-emerald-300 text-xs font-semibold flex items-center justify-center gap-1.5 transition">
              <i class="fa-solid fa-cloud"></i> Google Colab
            </button>
            <button id="host-btn-local" onclick="selectHost('local')" class="px-3 py-2 rounded-xl border border-slate-700 bg-slate-950 text-slate-400 hover:text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition">
              <i class="fa-solid fa-server"></i> Local Ollama
            </button>
          </div>
          <p id="host-desc" class="text-[11px] text-slate-400 mt-1.5">Using remote T4 GPU: deepseek-r1:14b & qwen3:8b.</p>
        </div>

        <!-- Date & Research Depth -->
        <div class="grid grid-cols-2 gap-3">
          <div>
            <label class="block text-xs font-medium text-slate-300 mb-1.5">Analysis Date</label>
            <input type="date" id="date-input" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none">
          </div>
          <div>
            <label class="block text-xs font-medium text-slate-300 mb-1.5">Research Depth</label>
            <select id="depth-select" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-2.5 py-2 text-xs text-white focus:border-emerald-500 focus:outline-none">
              <option value="1">1 Round (Fast)</option>
              <option value="2">2 Rounds (Balanced)</option>
              <option value="3">3 Rounds (Deep)</option>
            </select>
          </div>
        </div>

        <!-- Analysts Selection -->
        <div>
          <label class="block text-xs font-medium text-slate-300 mb-1.5">Analyst Agents</label>
          <div class="grid grid-cols-2 gap-2 text-xs">
            <label class="flex items-center space-x-2 bg-slate-950 border border-slate-800 rounded-lg p-2 cursor-pointer hover:border-slate-700">
              <input type="checkbox" id="analyst-market" checked class="rounded text-emerald-500 focus:ring-0">
              <span>Market / Tech</span>
            </label>
            <label class="flex items-center space-x-2 bg-slate-950 border border-slate-800 rounded-lg p-2 cursor-pointer hover:border-slate-700">
              <input type="checkbox" id="analyst-news" checked class="rounded text-emerald-500 focus:ring-0">
              <span>News / Macro</span>
            </label>
            <label class="flex items-center space-x-2 bg-slate-950 border border-slate-800 rounded-lg p-2 cursor-pointer hover:border-slate-700">
              <input type="checkbox" id="analyst-fundamentals" checked class="rounded text-emerald-500 focus:ring-0">
              <span>Fundamentals</span>
            </label>
            <label class="flex items-center space-x-2 bg-slate-950 border border-slate-800 rounded-lg p-2 cursor-pointer hover:border-slate-700">
              <input type="checkbox" id="analyst-social" checked class="rounded text-emerald-500 focus:ring-0">
              <span>Sentiment</span>
            </label>
          </div>
        </div>

        <!-- Launch Button -->
        <button id="run-btn" onclick="startAnalysis()" class="w-full py-3 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-500 hover:from-emerald-500 hover:to-teal-400 text-white font-semibold text-sm shadow-lg shadow-emerald-500/25 flex items-center justify-center gap-2 transition active:scale-[0.98]">
          <i class="fa-solid fa-play"></i> Run Multi-Agent Analysis
        </button>
      </div>

      <!-- Agent Workflow Status Pipeline -->
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl space-y-3">
        <h2 class="text-sm font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
          <i class="fa-solid fa-diagram-project text-teal-400"></i> Execution Pipeline
        </h2>
        <div class="space-y-2 text-xs" id="pipeline-list">
          <div class="flex items-center justify-between p-2 rounded-lg bg-slate-950 border border-slate-800" id="step-analysts">
            <span class="flex items-center gap-2"><i class="fa-solid fa-users text-slate-400"></i> I. Analysts Team</span>
            <span class="status-badge px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">idle</span>
          </div>
          <div class="flex items-center justify-between p-2 rounded-lg bg-slate-950 border border-slate-800" id="step-research">
            <span class="flex items-center gap-2"><i class="fa-solid fa-comments text-slate-400"></i> II. Bull / Bear Debate</span>
            <span class="status-badge px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">idle</span>
          </div>
          <div class="flex items-center justify-between p-2 rounded-lg bg-slate-950 border border-slate-800" id="step-trader">
            <span class="flex items-center gap-2"><i class="fa-solid fa-hand-holding-dollar text-slate-400"></i> III. Trader Proposal</span>
            <span class="status-badge px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">idle</span>
          </div>
          <div class="flex items-center justify-between p-2 rounded-lg bg-slate-950 border border-slate-800" id="step-risk">
            <span class="flex items-center gap-2"><i class="fa-solid fa-shield-halved text-slate-400"></i> IV. Risk Committee</span>
            <span class="status-badge px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">idle</span>
          </div>
          <div class="flex items-center justify-between p-2 rounded-lg bg-slate-950 border border-slate-800" id="step-portfolio">
            <span class="flex items-center gap-2"><i class="fa-solid fa-stamp text-slate-400"></i> V. Portfolio Manager</span>
            <span class="status-badge px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400">idle</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Right Content Area (8 Cols) -->
    <div class="lg:col-span-8 flex flex-col space-y-4">

      <!-- In-Page Completion Action Banner (Visible upon finish) -->
      <div id="ticker-completion-banner" class="hidden p-4 rounded-2xl bg-gradient-to-r from-emerald-950/80 via-slate-900 to-teal-950/80 border border-emerald-500/40 shadow-xl flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-3">
          <div class="w-10 h-10 rounded-xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center text-lg font-bold border border-emerald-500/30">
            <i class="fa-solid fa-circle-check"></i>
          </div>
          <div>
            <h3 class="text-sm font-bold text-white flex items-center gap-2" id="completion-title">
              Analysis Complete: <span id="completion-ticker" class="text-emerald-400"></span>
            </h3>
            <p class="text-xs text-slate-400" id="completion-subtitle">
              Rating: <span id="completion-rating" class="font-semibold text-emerald-300"></span> • Ready to read or download
            </p>
            <p class="text-xs text-slate-400" id="completion-quote"></p>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <button onclick="switchTab('report')" class="px-3.5 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white flex items-center gap-2 shadow-lg shadow-emerald-500/20 transition active:scale-[0.98]">
            <i class="fa-solid fa-book-open"></i> Read Report in Dashboard
          </button>
          <a id="btn-download-html" href="/api/report/download?format=html" download class="px-3.5 py-2 rounded-xl text-xs font-semibold bg-teal-600 hover:bg-teal-500 text-white flex items-center gap-2 shadow-lg shadow-teal-500/20 transition active:scale-[0.98]">
            <i class="fa-solid fa-file-arrow-down"></i> Download HTML Report
          </a>
          <a id="btn-download-md" href="/api/report/download?format=md" download class="px-3 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 flex items-center gap-1.5 transition">
            <i class="fa-solid fa-file-lines"></i> Markdown
          </a>
          <a href="/api/report" target="_blank" class="px-3 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 flex items-center gap-1.5 transition">
            <i class="fa-solid fa-arrow-up-right-from-square"></i> New Tab
          </a>
        </div>
      </div>

      <!-- View Switcher Tabs -->
      <div class="flex items-center justify-between border-b border-slate-800 pb-2">
        <div class="flex space-x-2">
          <button id="tab-live" onclick="switchTab('live')" class="px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-2">
            <i class="fa-solid fa-terminal"></i> Live Stream Log
          </button>
          <button id="tab-report" onclick="switchTab('report')" class="px-4 py-2 rounded-xl text-xs font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-2">
            <i class="fa-solid fa-file-contract"></i> Full Formatted Report
          </button>
        </div>
        <div id="status-pill" class="text-xs px-3 py-1 rounded-full bg-slate-800 text-slate-400 font-medium">Ready</div>
      </div>

      <!-- Live Log Stream Container -->
      <div id="panel-live" class="flex-1 bg-slate-900 border border-slate-800 rounded-2xl p-4 shadow-xl flex flex-col min-h-[560px]">
        <div class="flex flex-wrap items-center justify-between text-xs text-slate-400 pb-3 border-b border-slate-800 gap-2">
          <div class="flex items-center gap-2">
            <span class="w-2 h-2 rounded-full bg-emerald-400 animate-pulse"></span>
            <span class="font-medium text-slate-200">Real-time Uncropped Messages & Agent Tool Calls</span>
          </div>
          <div class="flex items-center gap-2.5">
            <div id="log-file-container" class="hidden text-[11px] text-slate-300 font-mono bg-slate-950 px-2.5 py-1 rounded-lg border border-slate-800 flex items-center gap-2">
              <i class="fa-solid fa-file-lines text-teal-400"></i>
              <span id="log-file-path" class="text-slate-300 truncate max-w-sm">--</span>
              <a href="/api/log" target="_blank" class="text-teal-400 hover:text-teal-300 ml-1 font-sans font-semibold text-[10px]" title="Open Raw Log in Browser">
                <i class="fa-solid fa-arrow-up-right-from-square"></i> Open Log
              </a>
            </div>
            <button onclick="clearLogs()" class="hover:text-slate-200 transition"><i class="fa-solid fa-trash-can"></i> Clear</button>
          </div>
        </div>
        <div id="log-container" class="flex-1 overflow-y-auto space-y-2.5 pt-3 mono text-xs leading-relaxed max-h-[600px]">
          <div class="text-slate-500 italic p-4 text-center">No analysis running. Fill in parameters and click "Run Multi-Agent Analysis" on the left.</div>
        </div>
      </div>

      <!-- Full Report Frame Container -->
      <div id="panel-report" class="hidden flex-1 bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden shadow-xl min-h-[620px] flex flex-col">
        <!-- Report Top Header with Action Buttons -->
        <div class="bg-slate-950 border-b border-slate-800 px-4 py-2.5 flex items-center justify-between">
          <div class="flex items-center space-x-2 text-xs">
            <i class="fa-solid fa-file-lines text-teal-400"></i>
            <span class="font-semibold text-slate-200">Generated Tauric Research HTML Report</span>
          </div>
          <div class="flex items-center space-x-2">
            <a href="/api/report/download?format=html" download class="px-3 py-1.5 rounded-lg bg-teal-600 hover:bg-teal-500 text-white text-xs font-semibold flex items-center gap-1.5 shadow transition">
              <i class="fa-solid fa-file-arrow-down"></i> Download HTML
            </a>
            <a href="/api/report/download?format=md" download class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold flex items-center gap-1.5 border border-slate-700 transition">
              <i class="fa-solid fa-file-lines"></i> Download MD
            </a>
            <a href="/api/report" target="_blank" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold flex items-center gap-1.5 border border-slate-700 transition">
              <i class="fa-solid fa-arrow-up-right-from-square"></i> New Tab
            </a>
          </div>
        </div>
        <iframe id="report-iframe" class="w-full flex-1 min-h-[600px] border-none bg-white" src="about:blank"></iframe>
      </div>

    </div>
  </main>

  <!-- ========================================== -->
  <!-- 2. VIEW: MUTUAL FUND (MF) ANALYSIS         -->
  <!-- ========================================== -->
  <main id="view-mf" class="view-panel hidden flex-1 max-w-7xl w-full mx-auto p-6 space-y-6">
    <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-5">
      <div class="flex items-center justify-between">
        <div>
          <h2 class="text-base font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-coins text-emerald-400"></i> Indian Mutual Fund (AMFI) Intelligence
          </h2>
          <p class="text-xs text-slate-400 mt-1">Live NAV, historical returns (CAGR), risk categorization, and AMFI scheme analytics</p>
        </div>
      </div>

      <!-- Search & Presets -->
      <div class="grid grid-cols-1 md:grid-cols-12 gap-4">
        <div class="md:col-span-8 relative">
          <label class="block text-xs font-medium text-slate-300 mb-1.5">Search AMFI Scheme Name or Scheme Code</label>
          <div class="flex gap-2">
            <input type="text" id="mf-query" value="Parag Parikh Flexi Cap" placeholder="e.g. Parag Parikh, Quant Small Cap, or scheme code 122639" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2.5 text-sm text-white focus:border-emerald-500 focus:outline-none">
            <button onclick="fetchMFDetails()" class="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-xs flex items-center gap-2 transition">
              <i class="fa-solid fa-magnifying-glass"></i> Analyze
            </button>
          </div>
          <!-- Autocomplete results dropdown -->
          <div id="mf-search-dropdown" class="hidden absolute left-0 right-0 top-full mt-1 bg-slate-950 border border-slate-800 rounded-xl shadow-2xl z-50 max-h-60 overflow-y-auto"></div>
        </div>
        <div class="md:col-span-4">
          <label class="block text-xs font-medium text-slate-300 mb-1.5">Popular Indian Mutual Funds</label>
          <div class="flex flex-wrap gap-1.5">
            <button onclick="loadMF('122639')" class="px-2 py-1 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">Parag Parikh Flexi Cap</button>
            <button onclick="loadMF('120828')" class="px-2 py-1 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">Quant Small Cap</button>
            <button onclick="loadMF('119598')" class="px-2 py-1 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">SBI Bluechip</button>
            <button onclick="loadMF('118778')" class="px-2 py-1 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">Nippon India Small Cap</button>
          </div>
        </div>
      </div>
    </div>

    <!-- MF Results Container -->
    <div id="mf-results" class="hidden space-y-6">
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-6">
        <div class="flex flex-wrap items-center justify-between border-b border-slate-800 pb-4 gap-4">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h3 id="mf-scheme-name" class="text-lg font-bold text-white">Scheme Name</h3>
              <span id="mf-plan-badge" class="px-2 py-0.5 rounded text-[11px] bg-cyan-500/20 text-cyan-300 border border-cyan-500/30">Plan Type</span>
              <span id="mf-type-badge" class="px-2 py-0.5 rounded text-[11px] bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">Open Ended</span>
              <span id="mf-code-badge" class="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-300 font-mono border border-slate-700">Code: --</span>
              <span id="mf-isin-badge" class="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-300 font-mono border border-slate-700">ISIN: --</span>
            </div>
            <p id="mf-meta" class="text-xs text-slate-400 mt-1">Fund House • Scheme Category</p>
          </div>
          <div class="flex items-center gap-4">
            <button onclick="launchMFAnalysis()" class="px-4 py-2 rounded-xl bg-gradient-to-r from-teal-500 to-emerald-500 hover:from-teal-400 hover:to-emerald-400 text-slate-950 font-bold text-xs flex items-center gap-2 shadow-lg shadow-teal-500/20 transition cursor-pointer">
              <i class="fa-solid fa-robot"></i> Run 12-Agent Analysis
            </button>
            <div class="text-right">
              <div class="text-xs text-slate-400">Current NAV</div>
              <div id="mf-nav" class="text-2xl font-bold text-emerald-400">₹0.00</div>
              <div id="mf-nav-date" class="text-[10px] text-slate-500">As of Date</div>
              <details class="mt-1 text-left">
                <summary class="cursor-pointer text-[10px] text-slate-500">Data sources and availability</summary>
                <div id="mf-provenance" class="text-[10px] text-slate-400 mt-1"></div>
              </details>
            </div>
          </div>
        </div>

        <section class="p-4 rounded-xl bg-slate-950 border border-slate-800">
          <div class="flex items-center justify-between mb-3">
            <h4 class="text-xs font-semibold uppercase tracking-wider text-slate-400">Historical NAV</h4>
            <span id="mf-chart-range" class="text-[11px] text-slate-500"></span>
          </div>
          <div id="mf-nav-chart" class="relative min-h-64" role="img" aria-label="Mutual fund NAV by date. Move the pointer over the chart to inspect a value."></div>
        </section>

        <!-- Fund Cost, Terms & Track Record Row -->
        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
            <div class="text-xs text-slate-400 flex items-center justify-between">
              <span>Total Expense Ratio (TER)</span>
              <i class="fa-solid fa-receipt text-cyan-400"></i>
            </div>
            <div id="mf-expense-ratio" class="text-base font-bold text-cyan-300">--</div>
            <div class="text-[11px] text-slate-500">Annual fund management cost</div>
          </div>

          <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
            <div class="text-xs text-slate-400 flex items-center justify-between">
              <span>Exit Load Policy</span>
              <i class="fa-solid fa-door-open text-amber-400"></i>
            </div>
            <div id="mf-exit-load" class="text-xs font-semibold text-slate-200 mt-1">--</div>
            <div class="text-[11px] text-slate-500">Redemption lock-in / penalty</div>
          </div>

          <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
            <div class="text-xs text-slate-400 flex items-center justify-between">
              <span>Historical Track Record</span>
              <i class="fa-solid fa-chart-line text-emerald-400"></i>
            </div>
            <div id="mf-track-record" class="text-base font-bold text-emerald-300">--</div>
            <div id="mf-history-bars" class="text-[11px] text-slate-500">Historical NAV observations</div>
          </div>
        </div>

        <!-- Returns KPI Cards -->
        <div class="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">1 Month</div>
            <div id="mf-ret-1m" class="text-base font-bold text-emerald-400 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">6 Months</div>
            <div id="mf-ret-6m" class="text-base font-bold text-emerald-400 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">1 Year (CAGR)</div>
            <div id="mf-ret-1y" class="text-base font-bold text-emerald-400 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">3 Years (CAGR)</div>
            <div id="mf-ret-3y" class="text-base font-bold text-emerald-400 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">5 Years (CAGR)</div>
            <div id="mf-ret-5y" class="text-base font-bold text-emerald-400 mt-1">--</div>
          </div>
        </div>

        <!-- Strategy Profile Card -->
        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
          <h4 class="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
            <i class="fa-solid fa-lightbulb text-amber-400"></i> Investment Strategy & Profiling
          </h4>
          <p id="mf-strategy" class="text-xs text-slate-300 leading-relaxed">Strategy insights and benchmark alignment details will appear here.</p>
        </div>
      </div>
    </div>
  </main>

  <!-- ========================================== -->
  <!-- 3. VIEW: ETF SCREENER                      -->
  <!-- ========================================== -->
  <main id="view-etf" class="view-panel hidden flex-1 max-w-7xl w-full mx-auto p-6 space-y-6">
    <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-5">
      <div class="flex items-center justify-between">
        <div>
          <h2 class="text-base font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-layer-group text-teal-400"></i> Indian Exchange Traded Funds (ETFs)
          </h2>
          <p class="text-xs text-slate-400 mt-1">Real-time quotes, 52-week price channels, volume liquidity, and underlying benchmark indexes</p>
        </div>
      </div>

      <!-- Input & Chips -->
      <div class="space-y-3">
        <label class="block text-xs font-medium text-slate-300">ETF Symbol (NSE)</label>
        <div class="flex max-w-md gap-2">
          <input type="text" id="etf-input" value="NIFTYBEES" class="w-full bg-slate-950 border border-slate-700 rounded-xl px-3.5 py-2.5 text-sm text-white uppercase focus:border-teal-500 focus:outline-none">
          <button onclick="fetchETFDetails()" class="px-5 py-2.5 rounded-xl bg-teal-600 hover:bg-teal-500 text-white font-semibold text-xs flex items-center gap-2 transition">
            <i class="fa-solid fa-chart-simple"></i> Lookup
          </button>
        </div>
        <div class="flex flex-wrap gap-1.5 pt-1">
          <button onclick="setETF('NIFTYBEES')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">NIFTYBEES (Nifty 50)</button>
          <button onclick="setETF('BANKBEES')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">BANKBEES (Nifty Bank)</button>
          <button onclick="setETF('GOLDBEES')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">GOLDBEES (Gold)</button>
          <button onclick="setETF('SILVERBEES')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">SILVERBEES (Silver)</button>
          <button onclick="setETF('ITBEES')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">ITBEES (IT Sector)</button>
          <button onclick="setETF('CPSEETF')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">CPSEETF (PSU)</button>
          <button onclick="setETF('MON100')" class="px-2.5 py-1 rounded-lg text-xs bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition">MON100 (Nasdaq 100)</button>
        </div>
      </div>
    </div>

    <!-- ETF Results Card -->
    <div id="etf-results" class="hidden bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-6">
      <!-- Header Row -->
      <div class="flex flex-wrap items-center justify-between border-b border-slate-800 pb-4 gap-4">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <h3 id="etf-name" class="text-xl font-bold text-white">ETF Name</h3>
            <span id="etf-badge" class="px-2 py-0.5 rounded text-[11px] bg-teal-500/20 text-teal-300 border border-teal-500/30">Asset Class</span>
            <span id="etf-symbol-badge" class="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-300 font-mono border border-slate-700">TICKER.NS</span>
            <span id="etf-exchange-badge" class="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-400 border border-slate-700">NSE India</span>
          </div>
          <p id="etf-benchmark" class="text-xs text-slate-400 mt-1">Underlying: Benchmark Index • NSE India</p>
        </div>
        <div class="flex items-center gap-4">
          <button onclick="launchETFAnalysis()" class="px-4 py-2 rounded-xl bg-gradient-to-r from-teal-500 to-emerald-500 hover:from-teal-400 hover:to-emerald-400 text-slate-950 font-bold text-xs flex items-center gap-2 shadow-lg shadow-teal-500/20 transition cursor-pointer">
            <i class="fa-solid fa-robot"></i> Run 12-Agent Analysis
          </button>
          <div class="text-right">
            <div class="text-xs text-slate-400">Current Market Price (CMP)</div>
            <div class="flex items-baseline justify-end gap-2">
              <div id="etf-price" class="text-2xl font-bold text-white">₹0.00</div>
              <span id="etf-change" class="text-xs font-semibold text-slate-400">--</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Price vs Official NAV, Valuation Status & TER Row -->
      <div id="etf-provenance" class="text-xs text-slate-400"></div>
      <div class="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Market Price vs NAV</span>
            <i class="fa-solid fa-scale-balanced text-teal-400"></i>
          </div>
          <div class="flex items-baseline justify-between mt-1">
            <span class="text-xs text-slate-400">CMP: <strong id="etf-cmp-display" class="text-white text-sm">₹0.00</strong></span>
            <span class="text-xs text-slate-400">NAV: <strong id="etf-nav-display" class="text-teal-300 text-sm">₹0.00</strong></span>
          </div>
          <div class="text-[11px] text-slate-500">Live official NAV from NSE</div>
        </div>

        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Price / NAV Ratio</span>
            <i class="fa-solid fa-calculator text-cyan-400"></i>
          </div>
          <div class="flex items-baseline gap-2 mt-1">
            <div id="etf-p-nav-ratio" class="text-base font-bold text-white">1.0000</div>
            <span id="etf-nav-status" class="px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">Fair Value</span>
          </div>
          <div class="text-[11px] text-slate-500">&lt;1.00 = Discount | &gt;1.00 = Premium</div>
        </div>

        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Expense Ratio (TER)</span>
            <i class="fa-solid fa-receipt text-amber-400"></i>
          </div>
          <div id="etf-expense-ratio" class="text-base font-bold text-amber-300 mt-1">--</div>
          <div class="text-[11px] text-slate-500">Annual management fee</div>
        </div>

        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Exit Load</span>
            <i class="fa-solid fa-door-open text-emerald-400"></i>
          </div>
          <div id="etf-exit-load" class="text-xs font-semibold text-slate-200 mt-1">Not disclosed</div>
          <div class="text-[11px] text-slate-500">Traded on NSE/BSE exchange</div>
        </div>
      </div>

      <!-- Intraday Price Action & Liquidity Row -->
      <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Today's Range (Low - High)</span>
            <i class="fa-solid fa-arrows-left-right text-slate-500"></i>
          </div>
          <div id="etf-day-range" class="text-base font-bold text-slate-200">₹0.00 — ₹0.00</div>
          <div class="text-[11px] text-slate-500">Prev Close: <span id="etf-prev-close" class="text-slate-300">₹0.00</span></div>
        </div>

        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Trading Volume & Avg</span>
            <i class="fa-solid fa-chart-column text-slate-500"></i>
          </div>
          <div class="flex items-baseline justify-between">
            <div id="etf-volume" class="text-base font-bold text-slate-200">--</div>
            <span class="text-[11px] text-slate-400">Avg: <strong id="etf-avg-volume" class="text-slate-300">--</strong></span>
          </div>
          <div class="text-[11px] text-slate-500">Shares traded today vs 30-day average</div>
        </div>

        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1">
          <div class="text-xs text-slate-400 flex items-center justify-between">
            <span>Daily Turnover & Liquidity</span>
            <i class="fa-solid fa-droplet text-teal-400"></i>
          </div>
          <div id="etf-turnover" class="text-base font-bold text-teal-300">₹0.00 Cr</div>
          <div id="etf-liquidity-rating" class="text-[11px] font-medium text-emerald-400">Liquidity Rating</div>
        </div>
      </div>

      <!-- 52-Week Range & Technical Moving Averages Row -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <!-- 52-Week Range Gauge -->
        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-3">
          <div class="flex justify-between items-center text-xs">
            <span class="text-slate-400">52-Week Channel:</span>
            <span id="etf-channel-pct" class="text-teal-400 font-semibold">50% in range</span>
          </div>
          <div class="flex justify-between text-xs text-slate-400">
            <span>Low: <strong id="etf-low" class="text-white">₹0.00</strong></span>
            <span>High: <strong id="etf-high" class="text-white">₹0.00</strong></span>
          </div>
          <div class="w-full bg-slate-800 h-2.5 rounded-full overflow-hidden relative">
            <div id="etf-range-bar" class="bg-gradient-to-r from-teal-500 to-emerald-400 h-2.5 rounded-full transition-all duration-500" style="width: 50%"></div>
          </div>
        </div>

        <!-- Technical Momentum & Moving Averages -->
        <div class="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-2">
          <div class="flex justify-between items-center text-xs">
            <span class="text-slate-400 font-semibold uppercase tracking-wider">Trend & Momentum:</span>
            <span id="etf-trend-stance" class="text-emerald-400 font-bold">Consolidating</span>
          </div>
          <div class="grid grid-cols-3 gap-2 pt-1 text-center">
            <div class="p-2 rounded-lg bg-slate-900 border border-slate-800/80">
              <div class="text-[10px] text-slate-400">50 DMA</div>
              <div id="etf-dma-50" class="text-xs font-bold text-slate-200 mt-0.5">--</div>
              <div id="etf-dma-50-diff" class="text-[10px] text-slate-500 mt-0.5">--</div>
            </div>
            <div class="p-2 rounded-lg bg-slate-900 border border-slate-800/80">
              <div class="text-[10px] text-slate-400">200 DMA</div>
              <div id="etf-dma-200" class="text-xs font-bold text-slate-200 mt-0.5">--</div>
              <div id="etf-dma-200-diff" class="text-[10px] text-slate-500 mt-0.5">--</div>
            </div>
            <div class="p-2 rounded-lg bg-slate-900 border border-slate-800/80">
              <div class="text-[10px] text-slate-400">14-Day RSI</div>
              <div id="etf-rsi-14" class="text-xs font-bold text-slate-200 mt-0.5">--</div>
              <div id="etf-rsi-signal" class="text-[10px] text-slate-500 mt-0.5">Neutral</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Trailing Historical Returns -->
      <div class="space-y-2">
        <h4 class="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
          <i class="fa-solid fa-clock-rotate-left text-teal-400"></i> Trailing Historical Returns
        </h4>
        <div class="grid grid-cols-2 md:grid-cols-5 gap-3">
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">1 Week</div>
            <div id="etf-ret-1w" class="text-base font-bold text-slate-500 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">1 Month</div>
            <div id="etf-ret-1m" class="text-base font-bold text-slate-500 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">3 Months</div>
            <div id="etf-ret-3m" class="text-base font-bold text-slate-500 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">6 Months</div>
            <div id="etf-ret-6m" class="text-base font-bold text-slate-500 mt-1">--</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950 border border-slate-800 text-center">
            <div class="text-[11px] text-slate-400">1 Year</div>
            <div id="etf-ret-1y" class="text-base font-bold text-slate-500 mt-1">--</div>
          </div>
        </div>
      </div>

      <!-- Dynamic Category Peer Alternatives (Ranked by Live Market Liquidity) -->
      <div class="space-y-3 pt-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h4 class="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-2">
            <i class="fa-solid fa-arrows-split-up-and-left text-teal-400"></i> Category Benchmark Alternatives (Ranked by Live Market Liquidity)
          </h4>
          <span class="text-[11px] text-slate-500 flex items-center gap-1.5">
            <i class="fa-solid fa-satellite-dish text-emerald-400"></i> Live outer feed from NSE India
          </span>
        </div>
        <p class="text-xs text-slate-400">
          Ranked dynamically by live orderflow turnover in ₹ Crore. High turnover ensures tighter bid-ask spreads and minimal tracking error.
        </p>
        <div id="etf-peers-list" class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
          <!-- Populated dynamically via JS -->
        </div>
      </div>
    </div>
  </main>

  <!-- ========================================== -->
  <!-- 4. VIEW: IPO INTELLIGENCE & 3-AGENT ENGINE  -->
  <!-- ========================================== -->
  <main id="view-ipo" class="view-panel hidden flex-1 max-w-7xl w-full mx-auto p-6 space-y-6">
    <div class="bg-slate-900 border border-purple-500/30 rounded-2xl p-6 shadow-2xl space-y-5">
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 class="text-base font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-rocket text-purple-400"></i> Indian IPO (DRHP) Intelligence & Multi-Agent Valuation Engine
          </h2>
          <p class="text-xs text-slate-400 mt-1">Prospectus DRHP restated financials, live GMP listing gains, Fresh vs. OFS capital flows, Groww-style pros/cons, and 3-agent committee</p>
        </div>
        <div class="flex items-center gap-2 text-xs text-emerald-400 font-mono bg-slate-950 px-3 py-1.5 rounded-lg border border-slate-800">
          <i class="fa-solid fa-bolt text-amber-400"></i> Parallel 4x LLM (Colab OLLAMA_NUM_PARALLEL=4)
        </div>
      </div>

      <!-- Live IPO Selection Dropdown -->
      <div class="p-4 rounded-2xl bg-slate-950/80 border border-slate-800 space-y-2">
        <label class="block text-xs font-medium text-slate-300 flex items-center justify-between">
          <span class="flex items-center gap-1.5">
            <i class="fa-solid fa-layer-group text-purple-400"></i>
            <span>Live Active & Upcoming Indian IPOs (Auto-Discovered)</span>
          </span>
          <button id="ipo-refresh-btn" onclick="loadIPODirectory(true)" class="text-[10px] text-purple-400 hover:text-purple-300 flex items-center gap-1 cursor-pointer transition" title="Refresh live feed from IPOWatch & NSE">
            <i class="fa-solid fa-rotate"></i> Live Refresh
          </button>
        </label>
        <div class="flex flex-col sm:flex-row gap-2">
          <div class="relative flex-1">
            <select id="ipo-dropdown-select" onchange="if(this.value) loadIPO(this.value)" class="w-full bg-slate-900 border border-slate-700 rounded-xl px-3.5 py-2.5 text-xs md:text-sm text-white focus:border-purple-500 focus:outline-none cursor-pointer appearance-none pr-10">
              <option value="">-- Loading Live Active & Upcoming Indian IPOs... --</option>
            </select>
            <div class="pointer-events-none absolute inset-y-0 right-0 flex items-center px-3.5 text-slate-400">
              <i class="fa-solid fa-chevron-down text-xs"></i>
            </div>
          </div>
          <button onclick="fetchIPODetails()" class="px-5 py-2.5 rounded-xl bg-purple-600 hover:bg-purple-500 text-white font-semibold text-xs flex items-center justify-center gap-2 transition cursor-pointer shrink-0">
            <i class="fa-solid fa-magnifying-glass"></i> Inspect DRHP
          </button>
          <input type="hidden" id="ipo-query" value="">
        </div>
      </div>
    </div>

    <!-- IPO Results Container -->
    <div id="ipo-results" class="space-y-6">

      <!-- Already Listed Company Warning Banner -->
      <div id="ipo-listed-alert" class="hidden p-5 rounded-2xl bg-blue-950/40 border border-blue-500/40 shadow-xl space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-3">
            <div class="w-10 h-10 rounded-xl bg-blue-500/20 border border-blue-500/30 flex items-center justify-center text-blue-400 text-lg">
              <i class="fa-solid fa-circle-check"></i>
            </div>
            <div>
              <div class="flex items-center gap-2">
                <h4 class="text-sm font-bold text-white">Already Listed on NSE / BSE</h4>
                <span id="ipo-listed-badge" class="px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-blue-500/20 text-blue-300 border border-blue-500/40">Unavailable</span>
              </div>
              <p class="text-xs text-blue-200/80 mt-0.5">
                This security has completed its IPO and actively trades on the secondary market. Pre-IPO ASBA bidding and Grey Market Premiums (GMP) are closed.
              </p>
            </div>
          </div>
          <button id="btn-switch-stock-banner" onclick="switchToStockAnalysis()" class="px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-bold text-xs flex items-center gap-2 shadow-lg shadow-blue-600/30 transition cursor-pointer">
            <i class="fa-solid fa-arrow-right-arrow-left"></i> Switch to Stock Analysis
          </button>
        </div>
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1 text-xs">
          <div class="p-2.5 rounded-lg bg-slate-950/80 border border-blue-900/40">
            <span class="text-[10px] text-slate-400 uppercase font-semibold">Listing Date</span>
            <div id="ipo-listed-date" class="text-xs font-bold text-white mt-0.5">28 Oct 2026</div>
          </div>
          <div class="p-2.5 rounded-lg bg-slate-950/80 border border-blue-900/40">
            <span class="text-[10px] text-slate-400 uppercase font-semibold">Issue Price</span>
            <div id="ipo-listed-issue-price" class="text-xs font-bold text-slate-200 mt-0.5">₹1,119.00</div>
          </div>
          <div class="p-2.5 rounded-lg bg-slate-950/80 border border-blue-900/40">
            <span class="text-[10px] text-slate-400 uppercase font-semibold">Listing Debut</span>
            <div id="ipo-listed-debut" class="text-xs font-bold text-emerald-400 mt-0.5">+21.36% (₹1,358)</div>
          </div>
          <div class="p-2.5 rounded-lg bg-slate-950/80 border border-blue-900/40">
            <span class="text-[10px] text-slate-400 uppercase font-semibold">Live CMP</span>
            <div id="ipo-listed-cmp" class="text-xs font-bold text-cyan-300 mt-0.5">₹1,431.30</div>
          </div>
        </div>
      </div>

      <!-- No Active DRHP / Not Found Alert -->
      <div id="ipo-not-found-alert" class="hidden p-6 rounded-2xl bg-slate-900 border border-amber-500/40 shadow-xl text-center space-y-3">
        <div class="w-12 h-12 rounded-full bg-amber-500/20 text-amber-400 border border-amber-500/30 flex items-center justify-center mx-auto text-xl">
          <i class="fa-solid fa-triangle-exclamation"></i>
        </div>
        <h4 class="text-base font-bold text-white" id="ipo-not-found-title">No Active DRHP Prospectus Found</h4>
        <p class="text-xs text-slate-400 max-w-lg mx-auto" id="ipo-not-found-desc">
          No public DRHP prospectus or upcoming IPO filing was found matching your query. If this company is already actively trading on NSE/BSE, search for its symbol in Stock Analysis.
        </p>
        <div class="pt-2 flex justify-center gap-3">
          <button onclick="switchToStockAnalysis()" class="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 font-bold text-xs flex items-center gap-2 border border-slate-700 cursor-pointer">
            <i class="fa-solid fa-chart-line text-purple-400"></i> Search in Stock Analysis
          </button>
        </div>
      </div>

      <!-- Top Header & Actions -->
      <div class="p-6 rounded-2xl bg-slate-900 border border-slate-800 shadow-xl flex flex-wrap items-center justify-between gap-4">
        <div class="space-y-1">
          <div class="flex flex-wrap items-center gap-2">
            <h3 id="ipo-name" class="text-2xl font-extrabold text-white">Jio Platforms Limited</h3>
            <span id="ipo-status" class="px-2.5 py-0.5 rounded text-[11px] font-bold bg-blue-500/20 text-blue-300 border border-blue-500/30">Already Listed on NSE/BSE</span>
            <span id="ipo-sector" class="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-300 border border-slate-700">Telecom & Digital Platforms</span>
            <span id="ipo-exchange" class="px-2 py-0.5 rounded text-[11px] bg-slate-800 text-slate-400 border border-slate-700 font-mono">NSE / BSE</span>
          </div>
          <p id="ipo-dates" class="text-xs text-slate-400">Issue: 21–23 Oct 2026 • Allotment: 26 Oct • Listed: 28 Oct 2026</p>
          <div id="ipo-provenance" class="text-xs text-slate-400"></div>
        </div>

        <div class="flex items-center gap-4">
          <button onclick="launchIPOAnalysis()" class="px-5 py-2.5 rounded-xl bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-500 hover:to-indigo-500 text-white font-bold text-xs flex items-center gap-2 shadow-lg shadow-purple-600/30 transition cursor-pointer">
            <i class="fa-solid fa-bolt text-amber-400"></i> Run Fast IPO Analysis (3 Agents)
          </button>
          <div class="text-right">
            <div class="text-[11px] text-slate-400 uppercase tracking-wider">Price Band</div>
            <div id="ipo-band" class="text-xl font-bold text-white">₹1,065 — ₹1,119</div>
            <div id="ipo-lot" class="text-[10px] text-slate-500">Lot: 12 Shares (Min ₹13,428)</div>
          </div>
        </div>
      </div>

      <!-- The 4 Action Verdict & Execution Plan Banner -->
      <div id="ipo-verdict-box" class="p-5 rounded-2xl bg-gradient-to-r from-purple-950/40 via-slate-900 to-indigo-950/40 border border-purple-500/40 space-y-3 shadow-xl">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <span class="text-xs text-slate-400 font-semibold uppercase tracking-wider">Primary Action Verdict:</span>
            <span id="ipo-verdict-badge" class="px-3.5 py-1.5 rounded-lg text-xs font-black bg-amber-500/20 text-amber-300 border border-amber-500/40 flex items-center gap-1.5">
              <i class="fa-solid fa-bolt"></i> FLIP ONLY (Apply for Listing Pop • Exit Day 1 Morning)
            </span>
          </div>
          <div class="flex items-center gap-2 text-xs text-emerald-400 font-mono">
            <i class="fa-solid fa-server"></i> <span>Parallel LLM Workers: 4 Active (Colab OLLAMA_NUM_PARALLEL=4)</span>
          </div>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-3 gap-3 pt-1 text-xs">
          <div class="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
            <span class="text-[10px] text-slate-500 uppercase font-bold">Bidding Price & Lot Sizing</span>
            <div id="ipo-bidding-rule" class="text-xs font-bold text-slate-200 mt-1">Bid strictly at Cut-Off (₹390) • Retail 1 Lot (38 shares)</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
            <span class="text-[10px] text-slate-500 uppercase font-bold">Listing Day Exit Plan</span>
            <div id="ipo-exit-rule" class="text-xs font-bold text-amber-300 mt-1">Sell 100% on Day 1 at 9:45 AM – 10:00 AM • Target ₹415+ (Stop-loss ₹385)</div>
          </div>
          <div class="p-3 rounded-xl bg-slate-950/80 border border-slate-800">
            <span class="text-[10px] text-slate-500 uppercase font-bold">Long-Term View & Reasoning</span>
            <div id="ipo-longterm-verdict" class="text-xs font-bold text-slate-300 mt-1">60.3% OFS Promoter Exit + Q1 PAT Net Loss (-₹611 Cr)</div>
          </div>
        </div>
      </div>

      <!-- Row 1: Key Quantitative Highlights -->
      <div class="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
        <!-- GMP Card -->
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-1">
          <div class="flex items-center justify-between text-xs text-slate-400">
            <span>Grey Market Premium (GMP)</span>
            <i class="fa-solid fa-fire text-amber-400"></i>
          </div>
          <div class="flex items-baseline gap-2">
            <div id="ipo-gmp" class="text-2xl font-black text-amber-300">+₹25.00</div>
            <span id="ipo-gain-pct" class="text-xs font-bold text-emerald-400">(+6.41% Est. Gain)</span>
          </div>
          <div class="text-[11px] text-slate-500">Est. Listing: <strong id="ipo-est-price" class="text-slate-200">₹415.00</strong></div>
        </div>

        <!-- Total Subscription -->
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-1">
          <div class="flex items-center justify-between text-xs text-slate-400">
            <span>Overall Subscription</span>
            <i class="fa-solid fa-users text-teal-400"></i>
          </div>
          <div id="ipo-sub-total" class="text-2xl font-black text-teal-300">3.59x</div>
          <div class="text-[11px] text-slate-500">Total bids received across all categories</div>
        </div>

        <!-- Bidding Breakdown -->
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-1">
          <div class="flex items-center justify-between text-xs text-slate-400">
            <span>Bidding Breakdown</span>
            <i class="fa-solid fa-chart-pie text-cyan-400"></i>
          </div>
          <div class="flex justify-between text-xs text-slate-300 pt-0.5">
            <span>QIB (Inst): <strong id="ipo-qib" class="text-emerald-400 font-bold">6.02x</strong></span>
            <span>NII: <strong id="ipo-nii" class="text-amber-400 font-bold">1.24x</strong></span>
          </div>
          <div class="text-[11px] text-slate-400">Retail (RII): <strong id="ipo-retail" class="text-teal-300 font-bold">1.14x</strong></div>
        </div>

        <!-- Total Issue Size & OFS Flag -->
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 space-y-1">
          <div class="flex items-center justify-between text-xs text-slate-400">
            <span>Total Issue Size</span>
            <i class="fa-solid fa-sack-dollar text-purple-400"></i>
          </div>
          <div id="ipo-size" class="text-2xl font-black text-white">₹11,327 Cr</div>
          <div id="ipo-ofs-flag" class="text-[11px] text-amber-400 font-medium">Fresh: ₹4,499 Cr • OFS: ₹6,828 Cr (60.3%)</div>
        </div>
      </div>

      <!-- Row 2: Capital Flow (Fresh vs OFS) & Objects of Issue -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <!-- OFS Breakdown Bar -->
        <div class="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3">
          <div class="flex items-center justify-between text-xs">
            <span class="font-bold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
              <i class="fa-solid fa-arrows-left-right text-purple-400"></i> Capital Flow: Fresh vs OFS Dilution
            </span>
            <span id="ipo-ofs-warning" class="text-amber-400 font-semibold text-[11px]"><i class="fa-solid fa-triangle-exclamation"></i> 60.3% Promoters Selling</span>
          </div>
          <div class="w-full bg-slate-800 h-3 rounded-full overflow-hidden flex">
            <div id="ipo-fresh-bar" class="bg-emerald-500 h-full transition-all duration-500" style="width: 39.7%"></div>
            <div id="ipo-ofs-bar" class="bg-rose-500 h-full transition-all duration-500" style="width: 60.3%"></div>
          </div>
          <div class="flex justify-between text-[11px] text-slate-400">
            <span class="flex items-center gap-1"><span class="w-2 h-2 rounded-full bg-emerald-500 inline-block"></span> Fresh Growth: <strong id="ipo-fresh-legend" class="text-white">₹4,499 Cr (39.7%)</strong></span>
            <span class="flex items-center gap-1"><span class="w-2 h-2 rounded-full bg-rose-500 inline-block"></span> OFS Promoter Exit: <strong id="ipo-ofs-legend" class="text-white">₹6,828 Cr (60.3%)</strong></span>
          </div>
        </div>

        <!-- Objects of Issue -->
        <div class="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-2">
          <h4 class="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
            <i class="fa-solid fa-bullseye text-cyan-400"></i> Where Will the Money Go? (Use of Proceeds)
          </h4>
          <div id="ipo-objects-container" class="grid grid-cols-2 gap-2 text-xs">
            <!-- Populated via JS -->
          </div>
        </div>
      </div>

      <!-- Row 3: QoQ Financial Acceleration Table -->
      <div class="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3">
        <div class="flex items-center justify-between">
          <h4 class="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-2">
            <i class="fa-solid fa-arrow-trend-up text-emerald-400"></i> Quarterly Financial Trajectory (Last 4 Quarters DRHP Restated)
          </h4>
          <span class="text-[11px] text-slate-500 font-mono">Figures in ₹ Crore (Restated)</span>
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-xs text-left">
            <thead>
              <tr class="border-b border-slate-800 text-slate-400">
                <th class="py-2.5 px-3">Metric</th>
                <th class="py-2.5 px-3">Q1 FY25</th>
                <th class="py-2.5 px-3">Q4 FY24</th>
                <th class="py-2.5 px-3">Q3 FY24</th>
                <th class="py-2.5 px-3">Q2 FY24</th>
                <th class="py-2.5 px-3">Trend Signal</th>
              </tr>
            </thead>
            <tbody id="ipo-financials-tbody" class="divide-y divide-slate-800/50">
              <!-- Populated via JS -->
            </tbody>
          </table>
        </div>
      </div>

      <!-- Row 4: Groww-Style Pros & Cons -->
      <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
        <!-- Pros Card -->
        <div class="p-5 rounded-2xl bg-slate-900 border border-emerald-500/30 space-y-3">
          <h4 class="text-xs font-bold text-emerald-400 uppercase tracking-wider flex items-center gap-2">
            <i class="fa-solid fa-thumbs-up"></i> Key Strengths & Business Pros
          </h4>
          <ul id="ipo-pros-list" class="text-xs text-slate-300 space-y-2 leading-relaxed">
            <!-- Populated via JS -->
          </ul>
        </div>

        <!-- Cons Card -->
        <div class="p-5 rounded-2xl bg-slate-900 border border-rose-500/30 space-y-3">
          <h4 class="text-xs font-bold text-rose-400 uppercase tracking-wider flex items-center gap-2">
            <i class="fa-solid fa-thumbs-down"></i> Key Risks & Business Cons
          </h4>
          <ul id="ipo-cons-list" class="text-xs text-slate-300 space-y-2 leading-relaxed">
            <!-- Populated via JS -->
          </ul>
        </div>
      </div>

      <!-- Row 5: Peer Relative Valuation Benchmark -->
      <div class="p-5 rounded-2xl bg-slate-900 border border-slate-800 space-y-3">
        <div class="flex items-center justify-between">
          <h4 class="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-2">
            <i class="fa-solid fa-scale-balanced text-teal-400"></i> Peer Valuation & Market Dominance Benchmark
          </h4>
          <span class="text-[11px] text-slate-500">Comparing asking valuation against best listed competitors</span>
        </div>

        <div class="overflow-x-auto">
          <table class="w-full text-xs text-left">
            <thead>
              <tr class="border-b border-slate-800 text-slate-400">
                <th class="py-2.5 px-3">Company</th>
                <th class="py-2.5 px-3">Market Cap / IPO Value</th>
                <th class="py-2.5 px-3">P/E Ratio</th>
                <th class="py-2.5 px-3">P/S (Price to Sales)</th>
                <th class="py-2.5 px-3">Market Share</th>
                <th class="py-2.5 px-3">EBITDA Margin</th>
                <th class="py-2.5 px-3">Valuation Verdict</th>
              </tr>
            </thead>
            <tbody id="ipo-peers-tbody" class="divide-y divide-slate-800/50">
              <!-- Populated via JS -->
            </tbody>
          </table>
        </div>
      </div>

    </div>
  </main>

  <!-- ========================================== -->
  <!-- 5. VIEW: PORTFOLIO AUDIT                   -->
  <!-- ========================================== -->
  <main id="view-portfolio" class="view-panel hidden flex-1 max-w-7xl w-full mx-auto p-6 space-y-6">
    <div class="bg-slate-900 border border-slate-800 rounded-2xl p-6 shadow-xl space-y-5">
      <div class="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 class="text-base font-bold text-white flex items-center gap-2">
            <i class="fa-solid fa-briefcase text-emerald-400"></i> Indian Stock Portfolio Health & Strategy Engine
          </h2>
          <p class="text-xs text-slate-400 mt-1">Real-time pricing, Screener.in fundamentals, sector skew (HHI index), and AI rebalancing advice</p>
        </div>
        <div class="flex items-center gap-2">
          <button onclick="loadSamplePortfolio('growth')" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs border border-slate-700 transition">
            <i class="fa-solid fa-bolt text-amber-400"></i> Load Growth Sample
          </button>
          <button onclick="loadSamplePortfolio('defensive')" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs border border-slate-700 transition">
            <i class="fa-solid fa-shield text-cyan-400"></i> Load Bluechip Sample
          </button>
        </div>
      </div>

      <!-- Holdings Grid Input -->
      <div class="space-y-3">
        <div class="flex items-center justify-between">
          <label class="text-xs font-semibold uppercase tracking-wider text-slate-400">Holdings List (Ticker, Quantity, Buy Price)</label>
          <button onclick="addHoldingRow()" class="text-xs text-emerald-400 hover:text-emerald-300 flex items-center gap-1">
            <i class="fa-solid fa-plus-circle"></i> Add Stock Row
          </button>
        </div>

        <div id="holdings-table-container" class="space-y-2">
          <!-- Dynamic Rows -->
        </div>

        <div class="pt-2 flex flex-wrap items-center justify-between gap-4">
          <div class="flex items-center space-x-2">
            <label class="text-xs text-slate-400">Available Cash (₹):</label>
            <input type="number" id="portfolio-cash" value="25000" class="w-32 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1 text-xs text-white">
          </div>
          <button id="btn-run-portfolio" onclick="runPortfolioAudit()" class="px-6 py-2.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-500 hover:from-emerald-500 hover:to-teal-400 text-white font-semibold text-xs flex items-center gap-2 shadow-lg shadow-emerald-500/20 transition active:scale-[0.98]">
            <i class="fa-solid fa-play"></i> Run Full Portfolio Audit
          </button>
        </div>
      </div>
    </div>

    <!-- Portfolio Results Container -->
    <div id="portfolio-results" class="hidden space-y-6">

      <!-- In-Page Action Bar (HTML Report Download & CSV Export) -->
      <div class="p-4 rounded-2xl bg-gradient-to-r from-emerald-950/80 via-slate-900 to-teal-950/80 border border-emerald-500/40 shadow-xl flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-3">
          <div class="w-10 h-10 rounded-xl bg-emerald-500/20 text-emerald-400 flex items-center justify-center text-lg font-bold border border-emerald-500/30">
            <i class="fa-solid fa-file-shield"></i>
          </div>
          <div>
            <h3 class="text-sm font-bold text-white">Portfolio Audit Completed</h3>
            <p class="text-xs text-slate-400">Download the self-contained Tauric Research styled report or export raw holdings CSV</p>
          </div>
        </div>
        <div class="flex items-center gap-2">
          <a href="/api/portfolio/download" download class="px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white flex items-center gap-2 shadow-lg shadow-emerald-500/20 transition">
            <i class="fa-solid fa-file-arrow-down"></i> Download Portfolio HTML Report
          </a>
          <button onclick="exportHoldingsCSV()" class="px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 flex items-center gap-1.5 transition">
            <i class="fa-solid fa-file-csv text-teal-400"></i> Export CSV
          </button>
        </div>
      </div>

      <!-- KPI Summary Cards -->
      <div class="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 shadow">
          <div class="text-xs text-slate-400">Invested Capital</div>
          <div id="port-invested" class="text-xl font-bold text-white mt-1">₹0.00</div>
        </div>
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 shadow">
          <div class="text-xs text-slate-400">Estimated Portfolio Value</div>
          <div id="port-current" class="text-xl font-bold text-white mt-1">₹0.00</div>
          <div id="port-quote-coverage" class="text-[10px] text-slate-400"></div>
        </div>
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 shadow">
          <div class="text-xs text-slate-400">Unrealized P&L</div>
          <div id="port-pnl" class="text-xl font-bold text-emerald-400 mt-1">₹0.00 (+0.0%)</div>
        </div>
        <div class="p-4 rounded-xl bg-slate-900 border border-slate-800 shadow">
          <div class="text-xs text-slate-400">Concentration (HHI Index)</div>
          <div id="port-hhi" class="text-xl font-bold text-cyan-400 mt-1">0.0</div>
          <div id="port-skew-risk" class="text-[10px] text-slate-400 mt-0.5">Balanced</div>
        </div>
      </div>

      <!-- Holdings Evaluation Matrix -->
      <div class="bg-slate-900 border border-slate-800 rounded-2xl p-5 shadow-xl space-y-3">
        <h3 class="text-sm font-bold text-white flex items-center gap-2">
          <i class="fa-solid fa-table text-emerald-400"></i> Stock-by-Stock Fundamentals & Action Matrix
        </h3>
        <div class="overflow-x-auto">
          <table class="w-full text-left text-xs border-collapse">
            <thead>
              <tr class="border-b border-slate-800 text-slate-400">
                <th class="py-2.5 px-3">Stock</th>
                <th class="py-2.5 px-3">Weight</th>
                <th class="py-2.5 px-3">P&L %</th>
                <th class="py-2.5 px-3">CMP (₹)</th>
                <th class="py-2.5 px-3">Stock P/E</th>
                <th class="py-2.5 px-3">Industry P/E</th>
                <th class="py-2.5 px-3">ROCE</th>
                <th class="py-2.5 px-3">Sentiment</th>
                <th class="py-2.5 px-3">Action</th>
              </tr>
            </thead>
            <tbody id="portfolio-holdings-tbody" class="divide-y divide-slate-800/60">
              <!-- Rendered rows -->
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </main>

  <!-- ========================================== -->
  <!-- 5. MODAL: SAVED REPORTS BROWSER            -->
  <!-- ========================================== -->
  <div id="modal-saved-reports" class="hidden fixed inset-0 bg-slate-950/80 backdrop-blur-sm z-50 flex items-center justify-center p-4">
    <div class="bg-slate-900 border border-slate-800 rounded-2xl max-w-2xl w-full p-6 shadow-2xl space-y-4">
      <div class="flex items-center justify-between border-b border-slate-800 pb-3">
        <h3 class="text-base font-bold text-white flex items-center gap-2">
          <i class="fa-solid fa-folder-open text-amber-400"></i> Saved Analysis Reports
        </h3>
        <button onclick="closeSavedReportsModal()" class="text-slate-400 hover:text-white text-lg">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>

      <p class="text-xs text-slate-400">Historical trading reports saved on disk under <code class="mono text-slate-300">~/.tradingagents/logs/reports/</code>.</p>

      <div id="saved-reports-list" class="max-h-80 overflow-y-auto space-y-2 pr-1 text-xs">
        <div class="text-center text-slate-500 py-6">Loading reports...</div>
      </div>

      <div class="border-t border-slate-800 pt-3 flex justify-end">
        <button onclick="closeSavedReportsModal()" class="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold transition">
          Close
        </button>
      </div>
    </div>
  </div>

  <script>
    const dashboardMarkets = __DASHBOARD_MARKETS__;
    let activeMarket = __DEFAULT_MARKET__;
    let activeView = 'ticker';
    const marketDrafts = new Map();
    let activeHost = 'colab';
    let pollInterval = null;
    let messageOffset = 0;
    let currentPortfolioHoldings = [];

    // Set today's date
    function localAnalysisDate() {
      const now = new Date();
      return [now.getFullYear(), now.getMonth() + 1, now.getDate()]
        .map(value => String(value).padStart(2, '0')).join('-');
    }
    document.getElementById('date-input').value = localAnalysisDate();

    // Initialize 3 default holding rows for portfolio audit
    loadSamplePortfolio('growth');

    function configureMarket(market, draft = {}) {
      activeMarket = market;
      const config = dashboardMarkets[market];
      document.getElementById('market-select').value = market;
      document.getElementById('market-hint').textContent = config.hint;

      const input = document.getElementById('ticker-input');
      input.placeholder = config.placeholder;
      input.value = draft.ticker || '';

      const select = document.getElementById('asset-type-select');
      select.replaceChildren(...Object.entries(config.options)
        .map(([value, label]) => new Option(label, value)));
      select.value = Object.hasOwn(config.options, draft.assetType)
        ? draft.assetType
        : config.default_asset_type;

      for (const button of document.querySelectorAll('nav [id^="nav-btn-"]')) {
        button.hidden = !config.views.includes(button.id.slice('nav-btn-'.length));
      }
      if (!config.views.includes(activeView)) switchNav('ticker');
      updateAssetPresets();
    }

    function selectMarket(market) {
      if (market === activeMarket || !Object.hasOwn(dashboardMarkets, market)) return;
      const ticker = document.getElementById('ticker-input').value;
      const assetType = document.getElementById('asset-type-select').value;
      marketDrafts.set(activeMarket, { ticker, assetType });
      configureMarket(market, marketDrafts.get(market));
    }

    function synchronizeMarket() {
      const ticker = document.getElementById('ticker-input').value.trim().toUpperCase();
      const market = /[.](NS|BO)$/.test(ticker)
        ? 'india'
        : /[.][A-Z][A-Z0-9]*$/.test(ticker) ? 'global' : activeMarket;
      if (market !== activeMarket) configureMarket(market, { ticker });
    }

    configureMarket(activeMarket);

    // Tab Navigation Switcher
    function switchNav(tab) {
      if (!dashboardMarkets[activeMarket].views.includes(tab)) return;
      activeView = tab;
      document.querySelectorAll('.view-panel').forEach(p => p.classList.add('hidden'));
      const navBtns = ['ticker', 'mf', 'etf', 'ipo', 'portfolio'];
      navBtns.forEach(t => {
        const btn = document.getElementById(`nav-btn-${t}`);
        if (!btn) return;
        if (t === tab) {
          btn.className = "px-3.5 py-1.5 rounded-lg font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-1.5 transition";
          btn.setAttribute('aria-current', 'page');
        } else {
          btn.className = "px-3.5 py-1.5 rounded-lg font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-1.5 transition";
          btn.removeAttribute('aria-current');
        }
      });
      const panel = document.getElementById(`view-${tab}`);
      if (panel) panel.classList.remove('hidden');
      if (tab === 'ipo') {
        loadIPODirectory();
        if (!document.getElementById('ipo-name') || document.getElementById('ipo-name').innerText === '') {
          fetchIPODetails();
        }
      }
    }

    function updateAssetPresets() {
      const config = dashboardMarkets[activeMarket];
      const mode = document.getElementById('asset-type-select').value;
      const presetType = mode === 'auto' ? 'stock' : mode;
      const container = document.getElementById('ticker-presets-container');
      container.replaceChildren();
      for (const [ticker, label] of config.presets[presetType] || []) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'px-2 py-0.5 rounded text-[11px] bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition';
        button.textContent = label;
        button.addEventListener('click', () => setTicker(ticker, presetType));
        container.appendChild(button);
      }
    }

    function setTicker(ticker, assetType) {
      document.getElementById('ticker-input').value = ticker;
      document.getElementById('asset-type-select').value = assetType;
      updateAssetPresets();
    }

    function setETF(t) {
      document.getElementById('etf-input').value = t;
      fetchETFDetails();
    }

    function selectHost(host) {
      activeHost = host;
      const colabBtn = document.getElementById('host-btn-colab');
      const localBtn = document.getElementById('host-btn-local');
      const desc = document.getElementById('host-desc');
      const display = document.getElementById('current-host-display');

      if (host === 'colab') {
        colabBtn.className = "px-3 py-2 rounded-xl border border-emerald-500 bg-emerald-500/10 text-emerald-300 text-xs font-semibold flex items-center justify-center gap-1.5 transition";
        localBtn.className = "px-3 py-2 rounded-xl border border-slate-700 bg-slate-950 text-slate-400 hover:text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition";
        desc.innerText = "Using remote T4 GPU: deepseek-r1:14b & qwen3:8b.";
        display.innerText = "Google Colab Hosted";
      } else {
        localBtn.className = "px-3 py-2 rounded-xl border border-emerald-500 bg-emerald-500/10 text-emerald-300 text-xs font-semibold flex items-center justify-center gap-1.5 transition";
        colabBtn.className = "px-3 py-2 rounded-xl border border-slate-700 bg-slate-950 text-slate-400 hover:text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition";
        desc.innerText = "Using local Ollama: qwen2.5-coder:1.5b & 7b.";
        display.innerText = "Local Ollama";
      }
    }

    function switchTab(tab) {
      const liveBtn = document.getElementById('tab-live');
      const reportBtn = document.getElementById('tab-report');
      const livePanel = document.getElementById('panel-live');
      const reportPanel = document.getElementById('panel-report');

      if (tab === 'live') {
        liveBtn.className = "px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-2";
        reportBtn.className = "px-4 py-2 rounded-xl text-xs font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-2";
        livePanel.classList.remove('hidden');
        reportPanel.classList.add('hidden');
      } else {
        reportBtn.className = "px-4 py-2 rounded-xl text-xs font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-2";
        liveBtn.className = "px-4 py-2 rounded-xl text-xs font-semibold text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent flex items-center gap-2";
        reportPanel.classList.remove('hidden');
        livePanel.classList.add('hidden');
        document.getElementById('report-iframe').src = '/api/report?t=' + Date.now();
      }
    }

    function clearLogs() {
      document.getElementById('log-container').innerHTML = '';
      messageOffset = 0;
    }

    async function startAnalysis() {
      synchronizeMarket();
      const ticker = document.getElementById('ticker-input').value.trim();
      const date = document.getElementById('date-input').value;
      const depth = document.getElementById('depth-select').value;
      const runBtn = document.getElementById('run-btn');
      const assetType = document.getElementById('asset-type-select') ? document.getElementById('asset-type-select').value : 'auto';

      const analysts = [];
      if (document.getElementById('analyst-market').checked) analysts.push('market');
      if (document.getElementById('analyst-news').checked) analysts.push('news');
      if (document.getElementById('analyst-fundamentals').checked) analysts.push('fundamentals');
      if (document.getElementById('analyst-social').checked) analysts.push('social');

      runBtn.disabled = true;
      runBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Initializing Agents...';
      clearLogs();
      document.getElementById('ticker-completion-banner').classList.add('hidden');

      try {
        const res = await fetch('/api/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ticker, date, depth, analysts, host: activeHost, asset_type: assetType, market: activeMarket }),
        });
        const data = await res.json();
        if (data.error) {
          alert(data.error);
          runBtn.disabled = false;
          runBtn.innerHTML = '<i class="fa-solid fa-play"></i> Run Multi-Agent Analysis';
          return;
        }

        switchTab('live');
        startPolling();
      } catch (err) {
        alert('Failed to connect: ' + err);
        runBtn.disabled = false;
        runBtn.innerHTML = '<i class="fa-solid fa-play"></i> Run Multi-Agent Analysis';
      }
    }

    function startPolling() {
      if (pollInterval) clearInterval(pollInterval);
      pollInterval = setInterval(pollStatus, 1500);
    }

    async function pollStatus() {
      try {
        const res = await fetch(`/api/status?offset=${messageOffset}`);
        const data = await res.json();

        // Update status pill
        const pill = document.getElementById('status-pill');
        if (data.log_file) {
          const lCont = document.getElementById('log-file-container');
          if (lCont) {
            lCont.classList.remove('hidden');
            document.getElementById('log-file-path').innerText = data.log_file;
          }
        }
        if (data.status === 'running') {
          pill.className = "text-xs px-3 py-1 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30 font-medium animate-pulse";
          pill.innerText = 'Analysis In Progress...';
        } else if (data.status === 'completed') {
          pill.className = "text-xs px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 font-medium";
          pill.innerText = 'Completed: ' + (data.final_decision || 'Success');
          clearInterval(pollInterval);
          document.getElementById('run-btn').disabled = false;
          document.getElementById('run-btn').innerHTML = '<i class="fa-solid fa-play"></i> Run Multi-Agent Analysis';

          // Show in-page completion banner
          const banner = document.getElementById('ticker-completion-banner');
          document.getElementById('completion-ticker').innerText = data.ticker || '';
          document.getElementById('completion-rating').innerText = data.final_decision || 'Unavailable';
          const quote = data.equity_quote;
          const quoteText = document.getElementById('completion-quote');
          quoteText.textContent = '';
          if (quote) {
            quoteText.textContent = quote.price == null
              ? 'Current price unavailable. Entry, target and stop-loss require a verified quote.'
              : `₹${quote.price.toFixed(2)} · ${quote.exchange} · ${quote.source}${quote.fallback ? ' (fallback)' : ''} · ${quote.observed_at} · ${quote.quote_type === 'delayed' ? 'Delayed' : 'Last session'}`;
          }
          banner.classList.remove('hidden');

          // Automatically switch to report
          switchTab('report');
        } else if (data.status === 'error') {
          pill.className = "text-xs px-3 py-1 rounded-full bg-rose-500/20 text-rose-300 border border-rose-500/30 font-medium";
          pill.innerText = 'Failed: ' + (data.error_message || 'Error');
          clearInterval(pollInterval);
          document.getElementById('run-btn').disabled = false;
          document.getElementById('run-btn').innerHTML = '<i class="fa-solid fa-play"></i> Run Multi-Agent Analysis';
        }

        // Update pipeline step badges
        updateBadge('step-analysts', data.agent_statuses.market === 'completed' && data.agent_statuses.news === 'completed');
        updateBadge('step-research', data.agent_statuses.researcher);
        updateBadge('step-trader', data.agent_statuses.trader);
        updateBadge('step-risk', data.agent_statuses.risk_mgmt);
        updateBadge('step-portfolio', data.agent_statuses.portfolio_manager);

        // Append new messages
        if (data.new_messages && data.new_messages.length > 0) {
          const container = document.getElementById('log-container');
          data.new_messages.forEach(msg => {
            const row = document.createElement('div');
            let color = 'text-slate-300';
            let tagBg = 'bg-slate-800 text-slate-300';

            if (msg.type === 'system') { color = 'text-cyan-400'; tagBg = 'bg-cyan-950/60 text-cyan-300 border border-cyan-800'; }
            else if (msg.type === 'error') { color = 'text-rose-400'; tagBg = 'bg-rose-950/60 text-rose-300 border border-rose-800'; }
            else if (msg.type === 'success') { color = 'text-emerald-400'; tagBg = 'bg-emerald-950/60 text-emerald-300 border border-emerald-800'; }

            row.className = "p-2 rounded bg-slate-950/70 border border-slate-800/80";
            row.innerHTML = `
              <div class="flex items-center space-x-2 mb-1">
                <span class="text-[10px] text-slate-500">${msg.timestamp}</span>
                <span class="text-[10px] px-1.5 py-0.5 rounded font-semibold ${tagBg}">[${msg.sender}]</span>
              </div>
              <div class="${color} break-words whitespace-pre-wrap">${escapeHtml(msg.content)}</div>
            `;
            container.appendChild(row);
          });
          messageOffset = data.total_messages;
          container.scrollTop = container.scrollHeight;
        }

      } catch (err) {
        console.error('Polling error:', err);
      }
    }

    function updateBadge(id, status) {
      const badge = document.querySelector(`#${id} .status-badge`);
      if (!badge) return;
      if (status === 'completed' || status === true) {
        badge.className = "status-badge px-2 py-0.5 rounded text-[10px] bg-emerald-500/20 text-emerald-400 border border-emerald-500/30";
        badge.innerText = 'done';
      } else if (status === 'in_progress') {
        badge.className = "status-badge px-2 py-0.5 rounded text-[10px] bg-amber-500/20 text-amber-400 border border-amber-500/30 animate-pulse";
        badge.innerText = 'active';
      } else {
        badge.className = "status-badge px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-500";
        badge.innerText = 'pending';
      }
    }

    // ==========================================
    // MUTUAL FUND CLIENT LOGIC
    // ==========================================
    function loadMF(code) {
      document.getElementById('mf-query').value = code;
      fetchMFDetails();
    }

    function launchMFAnalysis() {
      const q = document.getElementById('mf-query').value.trim();
      if (!q) return;
      switchNav('ticker');
      document.getElementById('ticker-input').value = q;
      document.getElementById('asset-type-select').value = 'mutual_fund';
      updateAssetPresets();
      startAnalysis();
    }

    function observationText(entry) {
      if (!entry) return 'Source and observation date unavailable';
      return [entry.source, entry.observed_on || 'observation date unavailable', entry.status].join(' · ');
    }

    function showObservations(id, provenance, labels) {
      const node = document.getElementById(id);
      node.replaceChildren();
      for (const [key, entry] of Object.entries(provenance || {})) {
        const line = document.createElement('div');
        line.textContent = `${labels[key] || key.replaceAll('_', ' ')} — ${observationText(entry)}`;
        node.appendChild(line);
      }
    }

    async function fetchMFDetails() {
      const q = document.getElementById('mf-query').value.trim();
      if (!q) return;

      console.log('📊 [MF Client] Fetching Mutual Fund details for:', q);
      const resultsDiv = document.getElementById('mf-results');
      resultsDiv.classList.add('hidden');

      try {
        const res = await fetch(`/api/mf/details?code=${encodeURIComponent(q)}`);
        const data = await res.json();
        console.log('📊 [MF Client] Received data:', data);
        if (data.error) {
          console.error('❌ [MF Client] API Error:', data.error);
          alert('Mutual Fund error: ' + data.error);
          return;
        }

        const meta = data.meta || {};
        const schemeName = data.scheme_name || meta.scheme_name || q;
        const fundHouse = data.fund_house || meta.fund_house || 'Undisclosed';
        const category = data.category || meta.scheme_category || 'Undisclosed';
        const nav = (data.latest_nav !== undefined && data.latest_nav !== null) ? data.latest_nav : data.current_nav;
        const navDate = data.nav_date || data.last_updated || 'Date unavailable';
        const ret = data.returns_cagr || data.returns || {};
        console.log('📊 [MF Client] Parsed Trailing Returns:', ret);

        document.getElementById('mf-scheme-name').innerText = schemeName;
        document.getElementById('mf-meta').innerText = `${fundHouse} • ${category}`;
        document.getElementById('mf-nav').innerText = nav != null ? `₹${Number(nav).toFixed(2)}` : 'N/A';
        document.getElementById('mf-nav-date').innerText = `As of ${navDate}`;
        showObservations('mf-provenance', data.provenance, {
          latest_nav: 'NAV', return_1M: '1M return', return_6M: '6M return',
          return_1Y: '1Y return', return_3Y: '3Y return', return_5Y: '5Y return'
        });

        const codeVal = data.scheme_code || meta.scheme_code || q;
        const isinVal = data.isin_growth || meta.isin_growth;
        const typeVal = data.scheme_type || meta.scheme_type || 'Undisclosed';
        const planVal = data.plan_type || meta.plan_type || 'Undisclosed';
        const expVal = data.expense_ratio || meta.expense_ratio || 'Not disclosed by the configured data source';
        const exitVal = data.exit_load || meta.exit_load || 'Not disclosed by the configured data source';
        const totalBars = data.history_bars_available || 0;
        const trackVal = data.track_record_years || (totalBars > 0 ? `~${(totalBars / 250).toFixed(1)} Years` : 'Unavailable');

        const codeBadge = document.getElementById('mf-code-badge');
        if (codeBadge) codeBadge.innerText = `Code: ${codeVal}`;
        const isinBadge = document.getElementById('mf-isin-badge');
        if (isinBadge) {
          isinBadge.innerText = isinVal ? `ISIN: ${isinVal}` : 'ISIN: Unavailable';
        }
        const typeBadge = document.getElementById('mf-type-badge');
        if (typeBadge) typeBadge.innerText = typeVal;
        const planBadge = document.getElementById('mf-plan-badge');
        if (planBadge) {
          planBadge.innerText = planVal;
          planBadge.className = planVal.includes('Direct')
            ? "px-2 py-0.5 rounded text-[11px] bg-teal-500/20 text-teal-300 border border-teal-500/30"
            : "px-2 py-0.5 rounded text-[11px] bg-cyan-500/20 text-cyan-300 border border-cyan-500/30";
        }

        const expEl = document.getElementById('mf-expense-ratio');
        if (expEl) expEl.innerText = expVal;
        const exitEl = document.getElementById('mf-exit-load');
        if (exitEl) exitEl.innerText = exitVal;
        const trackEl = document.getElementById('mf-track-record');
        if (trackEl) trackEl.innerText = trackVal;
        const histEl = document.getElementById('mf-history-bars');
        if (histEl) histEl.innerText = totalBars > 0 ? `${totalBars.toLocaleString()} daily NAV observations` : 'AMFI historical series';
        renderMutualFundChart(data.nav_series || []);

        setReturn('mf-ret-1m', ret['1M']);
        setReturn('mf-ret-6m', ret['6M']);
        setReturn('mf-ret-1y', ret['1Y']);
        setReturn('mf-ret-3y', ret['3Y']);
        setReturn('mf-ret-5y', ret['5Y']);

        document.getElementById('mf-strategy').innerText = data.recommendation_rationale ||
          'Strategy commentary is unavailable. Review the dated NAV history and reported returns above.';

        resultsDiv.classList.remove('hidden');
      } catch (err) {
        console.error('❌ [MF Client Error] Exception:', err);
        alert('Failed to load Mutual Fund details: ' + err);
      }
    }

    function renderMutualFundChart(series) {
      const container = document.getElementById('mf-nav-chart');
      const range = document.getElementById('mf-chart-range');
      if (!container) return;
      const points = series.filter(point => Number.isFinite(Number(point.nav)) && point.date);
      if (points.length < 2) {
        container.textContent = 'Historical NAV chart unavailable';
        if (range) range.textContent = '';
        return;
      }
      const width = 900, height = 300, left = 76, right = 20, top = 20, bottom = 48;
      const values = points.map(point => Number(point.nav));
      const dataMin = Math.min(...values), dataMax = Math.max(...values);
      const padding = (dataMax - dataMin) * 0.06 || dataMax * 0.01 || 1;
      const min = dataMin - padding, max = dataMax + padding;
      const spread = max - min;
      const plotWidth = width - left - right, plotHeight = height - top - bottom;
      const coordinates = points.map((point, index) => ({
        x: left + index * plotWidth / (points.length - 1),
        y: top + (max - Number(point.nav)) * plotHeight / spread,
      }));
      const line = coordinates.map(point => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
      const yTicks = Array.from({length: 5}, (_, index) => {
        const value = max - index * spread / 4;
        const y = top + index * plotHeight / 4;
        return `<line x1="${left}" y1="${y}" x2="${width-right}" y2="${y}" stroke="#1e293b"/>
          <text x="${left-10}" y="${y+4}" fill="#94a3b8" font-size="12" text-anchor="end">₹${value.toFixed(2)}</text>`;
      }).join('');
      const tickCount = Math.min(5, points.length);
      const xTicks = Array.from({length: tickCount}, (_, index) => {
        const pointIndex = Math.round(index * (points.length - 1) / (tickCount - 1));
        const x = coordinates[pointIndex].x;
        const label = escapeHtml(points[pointIndex].date);
        return `<line x1="${x}" y1="${height-bottom}" x2="${x}" y2="${height-bottom+5}" stroke="#64748b"/>
          <text x="${x}" y="${height-12}" fill="#94a3b8" font-size="11" text-anchor="middle">${label}</text>`;
      }).join('');
      container.innerHTML = `<svg id="mf-nav-svg" viewBox="0 0 ${width} ${height}" class="w-full h-72" preserveAspectRatio="none" aria-hidden="true">
        ${yTicks}
        <line x1="${left}" y1="${top}" x2="${left}" y2="${height-bottom}" stroke="#64748b"/>
        <line x1="${left}" y1="${height-bottom}" x2="${width-right}" y2="${height-bottom}" stroke="#64748b"/>
        <text x="18" y="${height/2}" fill="#94a3b8" font-size="12" text-anchor="middle" transform="rotate(-90 18 ${height/2})">NAV (₹)</text>
        <text x="${left + plotWidth/2}" y="${height-1}" fill="#94a3b8" font-size="12" text-anchor="middle">Date</text>
        <polyline points="${line}" fill="none" stroke="#34d399" stroke-width="2" vector-effect="non-scaling-stroke"/>
        ${xTicks}
        <line id="mf-nav-cursor-line" y1="${top}" y2="${height-bottom}" stroke="#cbd5e1" stroke-dasharray="4 4" visibility="hidden"/>
        <circle id="mf-nav-cursor-point" r="4" fill="#34d399" stroke="#ecfdf5" stroke-width="2" visibility="hidden"/>
      </svg>
      <div id="mf-nav-tooltip" class="pointer-events-none absolute hidden rounded-md border border-slate-600 bg-slate-900 px-2.5 py-1.5 text-xs text-white shadow-lg"></div>`;
      const svg = document.getElementById('mf-nav-svg');
      const cursorLine = document.getElementById('mf-nav-cursor-line');
      const cursorPoint = document.getElementById('mf-nav-cursor-point');
      const tooltip = document.getElementById('mf-nav-tooltip');
      container.onpointermove = event => {
        const bounds = svg.getBoundingClientRect();
        const viewX = (event.clientX - bounds.left) / bounds.width * width;
        const index = Math.max(0, Math.min(points.length - 1,
          Math.round((viewX - left) / plotWidth * (points.length - 1))));
        const point = coordinates[index];
        cursorLine.setAttribute('x1', point.x);
        cursorLine.setAttribute('x2', point.x);
        cursorLine.setAttribute('visibility', 'visible');
        cursorPoint.setAttribute('cx', point.x);
        cursorPoint.setAttribute('cy', point.y);
        cursorPoint.setAttribute('visibility', 'visible');
        tooltip.textContent = `${points[index].date} · ₹${values[index].toFixed(4)}`;
        tooltip.classList.remove('hidden');
        tooltip.style.left = `${Math.min(82, Math.max(0, (event.clientX - container.getBoundingClientRect().left) / container.clientWidth * 100))}%`;
        tooltip.style.top = `${Math.max(0, (event.clientY - container.getBoundingClientRect().top) / container.clientHeight * 100 - 12)}%`;
      };
      container.onpointerleave = () => {
        cursorLine.setAttribute('visibility', 'hidden');
        cursorPoint.setAttribute('visibility', 'hidden');
        tooltip.classList.add('hidden');
      };
      if (range) range.textContent = `${points[0].date} to ${points[points.length - 1].date}`;
    }

    function setReturn(id, val) {
      const el = document.getElementById(id);
      if (!el) return;
      if (val !== undefined && val !== null) {
        const num = parseFloat(val);
        el.innerText = `${num >= 0 ? '+' : ''}${num.toFixed(1)}%`;
        el.className = num >= 0 ? "text-base font-bold text-emerald-400 mt-1" : "text-base font-bold text-rose-400 mt-1";
      } else {
        el.innerText = "N/A";
        el.className = "text-base font-bold text-slate-500 mt-1";
      }
    }

    // ==========================================
    // ETF CLIENT LOGIC
    // ==========================================
    function launchETFAnalysis() {
      const ticker = document.getElementById('etf-input').value.trim();
      if (!ticker) return;
      const canonical = ticker.endsWith('.NS') || ticker.endsWith('.BO') ? ticker : `${ticker}.NS`;
      switchNav('ticker');
      document.getElementById('ticker-input').value = canonical;
      document.getElementById('asset-type-select').value = 'etf';
      updateAssetPresets();
      startAnalysis();
    }

    async function fetchETFDetails() {
      const ticker = document.getElementById('etf-input').value.trim();
      if (!ticker) return;

      console.log('📊 [ETF Client] Fetching ETF details for:', ticker);
      const resDiv = document.getElementById('etf-results');
      resDiv.classList.add('hidden');

      try {
        const res = await fetch(`/api/etf/details?ticker=${encodeURIComponent(ticker)}`);
        const data = await res.json();
        console.log('📊 [ETF Client] Received data:', data);
        if (data.error) {
          console.error('❌ [ETF Client] API Error:', data.error);
          alert('ETF error: ' + data.error);
          return;
        }

        document.getElementById('etf-name').innerText = data.name || ticker;
        document.getElementById('etf-badge').innerText = data.asset_class || 'Exchange Traded Fund';
        const symBadge = document.getElementById('etf-symbol-badge');
        if (symBadge) symBadge.innerText = data.canonical_symbol || `${ticker}.NS`;
        const exchBadge = document.getElementById('etf-exchange-badge');
        if (exchBadge) exchBadge.innerText = data.exchange || 'NSE / BSE India';
        document.getElementById('etf-benchmark').innerText = `Underlying: ${data.underlying_benchmark || 'Broad Market Index'} • ${data.exchange || 'NSE / BSE India'}`;
        const priceText = data.current_price != null ? `₹${Number(data.current_price).toFixed(2)}` : 'N/A';
        document.getElementById('etf-price').innerText = priceText;
        showObservations('etf-provenance', data.provenance, {current_price: 'Market price', nav: 'NAV'});

        // Price vs Official NAV and TER
        const navP = Number.isFinite(Number(data.nav)) ? Number(data.nav) : null;
        const cmpDisplay = document.getElementById('etf-cmp-display');
        if (cmpDisplay) cmpDisplay.innerText = priceText;
        const navDisplay = document.getElementById('etf-nav-display');
        if (navDisplay) navDisplay.innerText = navP > 0 ? `₹${navP.toFixed(2)}` : 'N/A';

        const pNavRatio = parseFloat(data.price_to_nav_ratio || 1.0);
        const ratioEl = document.getElementById('etf-p-nav-ratio');
        if (ratioEl) ratioEl.innerText = (data.price_to_nav_ratio && navP > 0) ? pNavRatio.toFixed(4) : '--';

        const navStatusEl = document.getElementById('etf-nav-status');
        if (navStatusEl) {
        const premPct = Number.isFinite(Number(data.nav_premium_discount_pct)) ? Number(data.nav_premium_discount_pct) : null;
          if (data.price_to_nav_ratio && navP > 0) {
            if (premPct > 0.20) {
              navStatusEl.innerText = `+${premPct.toFixed(2)}% Premium`;
              navStatusEl.className = "px-2 py-0.5 rounded text-[10px] font-semibold bg-amber-500/20 text-amber-300 border border-amber-500/30";
            } else if (premPct < -0.20) {
              navStatusEl.innerText = `${premPct.toFixed(2)}% Discount`;
              navStatusEl.className = "px-2 py-0.5 rounded text-[10px] font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30";
            } else {
              navStatusEl.innerText = "Fair Value (~NAV)";
              navStatusEl.className = "px-2 py-0.5 rounded text-[10px] font-semibold bg-teal-500/20 text-teal-300 border border-teal-500/30";
            }
          } else {
            navStatusEl.innerText = data.nav_status || "Price or NAV unavailable";
            navStatusEl.className = "px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-800 text-slate-300 border border-slate-700";
          }
        }

        const expEl = document.getElementById('etf-expense-ratio');
        if (expEl) expEl.innerText = data.expense_ratio || 'Not disclosed by the configured data source';
        const exitEl = document.getElementById('etf-exit-load');
        if (exitEl) exitEl.innerText = data.exit_load || 'Not disclosed by the configured data source';

        // Day change (+/-)
        const dayChg = data.day_change;
        const dayPct = data.day_change_percent;
        const chgEl = document.getElementById('etf-change');
        if (chgEl) {
          chgEl.innerText = Number.isFinite(dayChg) && Number.isFinite(dayPct) ? `${dayChg >= 0 ? '+' : ''}₹${dayChg.toFixed(2)} (${dayPct >= 0 ? '+' : ''}${dayPct.toFixed(2)}%)` : 'Unavailable';
          chgEl.className = Number.isFinite(dayPct) && dayPct >= 0 ? "text-xs font-semibold text-emerald-400" : "text-xs font-semibold text-rose-400";
        }

        // Intraday Range & Prev Close
        const dLow = parseFloat(data.day_low || 0);
        const dHigh = parseFloat(data.day_high || 0);
        const pClose = parseFloat(data.prev_close || 0);
        const dayRangeEl = document.getElementById('etf-day-range');
        if (dayRangeEl) dayRangeEl.innerText = `₹${dLow.toFixed(2)} — ₹${dHigh.toFixed(2)}`;
        const prevCloseEl = document.getElementById('etf-prev-close');
        if (prevCloseEl) prevCloseEl.innerText = `₹${pClose.toFixed(2)}`;

        // Volume & Turnover
        document.getElementById('etf-volume').innerText = (data.volume || 0).toLocaleString();
        document.getElementById('etf-avg-volume').innerText = (data.average_volume || 0).toLocaleString();
        const tCr = parseFloat(data.turnover_cr || 0);
        const turnoverEl = document.getElementById('etf-turnover');
        if (turnoverEl) turnoverEl.innerText = `₹${tCr.toFixed(2)} Cr`;
        const liqEl = document.getElementById('etf-liquidity-rating');
        if (liqEl) liqEl.innerText = data.liquidity_rating || 'Moderate Liquidity';

        // 52-Week Range Channel
        const high = parseFloat(data['52_week_high'] || 0);
        const low = parseFloat(data['52_week_low'] || 0);
        const curr = parseFloat(data.current_price || 0);
        document.getElementById('etf-low').innerText = `₹${low.toFixed(2)}`;
        document.getElementById('etf-high').innerText = `₹${high.toFixed(2)}`;

        let pct = parseFloat(data['52_week_range_pct'] || 50);
        if (high > low) {
          pct = Math.max(0, Math.min(100, Math.round(((curr - low) / (high - low)) * 100)));
        }
        const chanEl = document.getElementById('etf-channel-pct');
        if (chanEl) chanEl.innerText = `${pct}% in 52W range`;
        document.getElementById('etf-range-bar').style.width = `${pct}%`;

        // Technical Moving Averages & RSI
        const trendEl = document.getElementById('etf-trend-stance');
        if (trendEl) trendEl.innerText = data.trend_signal || 'Consolidating';
        const dma50 = parseFloat(data.dma_50 || 0);
        const dma200 = parseFloat(data.dma_200 || 0);
        const dma50Diff = parseFloat(data.dma_50_diff || 0);
        const dma200Diff = parseFloat(data.dma_200_diff || 0);
        const dma50El = document.getElementById('etf-dma-50');
        if (dma50El) dma50El.innerText = dma50 ? `₹${dma50.toFixed(2)}` : '--';
        const dma50DiffEl = document.getElementById('etf-dma-50-diff');
        if (dma50DiffEl) dma50DiffEl.innerText = dma50 ? `${dma50Diff >= 0 ? '+' : ''}${dma50Diff.toFixed(1)}% vs CMP` : '--';
        const dma200El = document.getElementById('etf-dma-200');
        if (dma200El) dma200El.innerText = dma200 ? `₹${dma200.toFixed(2)}` : '--';
        const dma200DiffEl = document.getElementById('etf-dma-200-diff');
        if (dma200DiffEl) dma200DiffEl.innerText = dma200 ? `${dma200Diff >= 0 ? '+' : ''}${dma200Diff.toFixed(1)}% vs CMP` : '--';

        const rsi = data.rsi_14 !== null && data.rsi_14 !== undefined ? parseFloat(data.rsi_14) : null;
        const rsiEl = document.getElementById('etf-rsi-14');
        const rsiSig = document.getElementById('etf-rsi-signal');
        if (rsiEl && rsiSig) {
          if (rsi !== null) {
            rsiEl.innerText = rsi.toFixed(1);
            if (rsi <= 30) {
              rsiSig.innerText = 'Oversold';
              rsiSig.className = 'text-[10px] text-emerald-400 font-bold mt-0.5';
            } else if (rsi >= 70) {
              rsiSig.innerText = 'Overbought';
              rsiSig.className = 'text-[10px] text-rose-400 font-bold mt-0.5';
            } else {
              rsiSig.innerText = 'Neutral Momentum';
              rsiSig.className = 'text-[10px] text-slate-400 mt-0.5';
            }
          } else {
            rsiEl.innerText = '--';
            rsiSig.innerText = 'N/A';
          }
        }

        // Trailing Returns
        const ret = data.returns || {};
        console.log('📊 [ETF Client] Trailing returns data:', ret);
        setReturn('etf-ret-1w', ret['1W']);
        setReturn('etf-ret-1m', ret['1M']);
        setReturn('etf-ret-3m', ret['3M']);
        setReturn('etf-ret-6m', ret['6M']);
        setReturn('etf-ret-1y', ret['1Y']);

        // Dynamic Peer Alternatives (Outer source from NSE)
        const peersList = document.getElementById('etf-peers-list');
        if (peersList) {
          peersList.innerHTML = '';
          const peers = data.peers || [];
          if (peers.length === 0) {
            peersList.innerHTML = '<div class="col-span-full p-4 text-center text-xs text-slate-500 bg-slate-950 rounded-xl border border-slate-800">No category peer alternatives found in outer NSE feed.</div>';
          } else {
            peers.forEach(p => {
              const sym = p.ticker || '';
              const ltp = parseFloat(p.price || 0).toFixed(2);
              const navVal = parseFloat(p.nav || 0);
              const ratio = parseFloat(p.price_to_nav_ratio || 1.0);
              const pDisc = parseFloat(p.nav_premium_discount_pct || 0);
              const tVal = parseFloat(p.turnover_cr || 0).toFixed(2);
              const chg = parseFloat(p.day_change_pct || 0);
              const chgColor = chg >= 0 ? 'text-emerald-400' : 'text-rose-400';
              const ter = p.expense_ratio || 'Not disclosed';

              let discBadgeClass = "bg-slate-800 text-slate-300 border-slate-700";
              let discText = "Fair Value";
              if (navVal > 0) {
                if (pDisc > 0.20) {
                  discBadgeClass = "bg-amber-500/20 text-amber-300 border-amber-500/30";
                  discText = `+${pDisc.toFixed(2)}% Prem`;
                } else if (pDisc < -0.20) {
                  discBadgeClass = "bg-emerald-500/20 text-emerald-300 border-emerald-500/30";
                  discText = `${pDisc.toFixed(2)}% Disc`;
                } else {
                  discBadgeClass = "bg-teal-500/20 text-teal-300 border-teal-500/30";
                  discText = "~NAV Fair";
                }
              }

              const card = document.createElement('div');
              card.className = "p-3 rounded-xl bg-slate-950 border border-slate-800 hover:border-teal-500/50 transition flex flex-col justify-between space-y-2 cursor-pointer group";
              card.onclick = () => setETF(sym);
              card.innerHTML = `
                <div>
                  <div class="flex items-center justify-between">
                    <span class="font-bold text-xs text-white group-hover:text-teal-400 transition">${sym}</span>
                    <span class="text-[10px] font-semibold ${chgColor}">${chg >= 0 ? '+' : ''}${chg.toFixed(2)}%</span>
                  </div>
                  <div class="text-[10px] text-slate-400 line-clamp-1 mt-0.5">${p.name || sym}</div>
                </div>
                <div class="space-y-1.5 pt-1 border-t border-slate-900">
                  <div class="flex items-center justify-between text-[11px]">
                    <span class="text-slate-200 font-semibold">₹${ltp}</span>
                    <span class="text-[10px] px-1.5 py-0.5 rounded border font-mono ${discBadgeClass}">${discText}</span>
                  </div>
                  <div class="flex items-center justify-between text-[10px] text-slate-500 font-mono">
                    <span>P/NAV: <strong class="text-slate-300 font-normal">${navVal > 0 ? ratio.toFixed(4) : '--'}</strong></span>
                    <span>TER: <strong class="text-amber-300/80 font-normal">${ter.replace(' p.a.', '')}</strong></span>
                  </div>
                </div>
                <div class="pt-1 border-t border-slate-900/60 flex items-center justify-between text-[10px] text-slate-400">
                  <span>Turnover</span>
                  <span class="text-teal-400 font-mono font-semibold">₹${tVal} Cr</span>
                </div>
              `;
              peersList.appendChild(card);
            });
          }
        }

        resDiv.classList.remove('hidden');
      } catch (err) {
        console.error('❌ [ETF Client Error] Exception:', err);
        alert('Failed to load ETF: ' + err);
      }
    }

    // ==========================================
    // IPO CLIENT LOGIC
    // ==========================================
    async function loadIPODirectory(forceRefresh = false) {
      const refreshBtn = document.getElementById('ipo-refresh-btn');
      if (refreshBtn) refreshBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Refreshing...';
      try {
        const res = await fetch('/api/ipo/directory');
        const ipos = await res.json();
        if (!Array.isArray(ipos) || ipos.length === 0) return;
        const select = document.getElementById('ipo-dropdown-select');
        if (!select) return;

        const currentVal = select.value || (document.getElementById('ipo-query') ? document.getElementById('ipo-query').value.trim() : '');
        select.innerHTML = '<option value="">-- Select Active or Upcoming IPO to Inspect --</option>';

        const openGroup = document.createElement('optgroup');
        openGroup.label = '🔥 Open for Bidding';
        const upcomingGroup = document.createElement('optgroup');
        upcomingGroup.label = '📅 Upcoming IPOs';
        const closedGroup = document.createElement('optgroup');
        closedGroup.label = '📋 Recently Closed / Listed Benchmarks';

        let hasMatch = false;

        ipos.forEach(item => {
          const opt = document.createElement('option');
          const val = item.name || item.symbol;
          opt.value = val;
          const cleanName = (item.name || item.symbol || '').replace(' Limited', '').replace(' Ltd', '');
          const gmpStr = item.gmp && item.gmp > 0 ? `+₹${item.gmp}` : (item.gmp === 0 ? 'GMP ₹0' : 'GMP TBA');
          const st = item.status || 'Active';
          const type = (item.category || '').toLowerCase() === 'sme' ? 'SME' : 'Mainboard';
          const bandStr = item.price_band_str ? ` (${item.price_band_str})` : (item.cut_off_price ? ` (₹${item.cut_off_price})` : '');

          opt.innerText = `${cleanName} [${type}] — ${st} • ${gmpStr}${bandStr}`;

          if (currentVal && (val.toLowerCase() === currentVal.toLowerCase() || (item.symbol && item.symbol.toLowerCase() === currentVal.toLowerCase()))) {
            opt.selected = true;
            hasMatch = true;
          }

          if (st === 'Open') {
            openGroup.appendChild(opt);
          } else if (st === 'Upcoming') {
            upcomingGroup.appendChild(opt);
          } else {
            closedGroup.appendChild(opt);
          }
        });

        if (openGroup.children.length > 0) select.appendChild(openGroup);
        if (upcomingGroup.children.length > 0) select.appendChild(upcomingGroup);
        if (closedGroup.children.length > 0) select.appendChild(closedGroup);

        if (!hasMatch && currentVal) {
          for (let i = 0; i < select.options.length; i++) {
            if (select.options[i].value && (select.options[i].value.toLowerCase().includes(currentVal.toLowerCase()) ||
                currentVal.toLowerCase().includes(select.options[i].value.toLowerCase()))) {
              select.selectedIndex = i;
              hasMatch = true;
              break;
            }
          }
        }

        if (!hasMatch && select.options.length > 1) {
          select.selectedIndex = 1;
        }

        const hiddenInput = document.getElementById('ipo-query');
        if (hiddenInput && select.value) {
          hiddenInput.value = select.value;
        }
      } catch (e) {
        console.warn('Failed to load live IPO directory:', e);
      } finally {
        if (refreshBtn) refreshBtn.innerHTML = '<i class="fa-solid fa-rotate"></i> Live Refresh';
      }
    }

    function loadIPO(symbol) {
      if (!symbol) return;
      const hiddenInput = document.getElementById('ipo-query');
      if (hiddenInput) hiddenInput.value = symbol;
      const select = document.getElementById('ipo-dropdown-select');
      if (select) {
        for (let i = 0; i < select.options.length; i++) {
          if (select.options[i].value && (select.options[i].value.toLowerCase() === symbol.toLowerCase() ||
              select.options[i].innerText.toLowerCase().includes(symbol.toLowerCase()))) {
            select.selectedIndex = i;
            break;
          }
        }
      }
      fetchIPODetails();
    }

    let currentIPOLabeledTicker = '';

    function switchToStockAnalysis(ticker) {
      const sym = ticker || currentIPOLabeledTicker || '';
      switchNav('ticker');
      const tInput = document.getElementById('ticker-input');
      if (tInput) {
        tInput.value = sym;
      }
      const assetSelect = document.getElementById('asset-type-select');
      if (assetSelect) {
        assetSelect.value = 'stock';
        if (typeof updateAssetPresets === 'function') {
          updateAssetPresets();
        }
      }
    }

    function launchIPOAnalysis() {
      const select = document.getElementById('ipo-dropdown-select');
      const hiddenInput = document.getElementById('ipo-query');
      const q = (select && select.value) ? select.value.trim() : (hiddenInput ? hiddenInput.value.trim() : '');
      if (!q) return;
      switchNav('ticker');
      document.getElementById('ticker-input').value = q;
      document.getElementById('asset-type-select').value = 'ipo';
      document.getElementById('date-input').value = localAnalysisDate();
      updateAssetPresets();
      startAnalysis();
    }

    async function fetchIPODetails() {
      const select = document.getElementById('ipo-dropdown-select');
      const hiddenInput = document.getElementById('ipo-query');
      let q = (select && select.value) ? select.value.trim() : (hiddenInput ? hiddenInput.value.trim() : '');
      if (!q && select && select.options.length > 1) {
        select.selectedIndex = 1;
        q = select.value.trim();
      }
      if (!q) return;
      if (hiddenInput) hiddenInput.value = q;

      if (select) {
        for (let i = 0; i < select.options.length; i++) {
          if (select.options[i].value && (select.options[i].value.toLowerCase() === q.toLowerCase() ||
              select.options[i].innerText.toLowerCase().includes(q.toLowerCase()))) {
            select.selectedIndex = i;
            break;
          }
        }
      }

      console.log('🚀 [IPO Client] Fetching IPO details for:', q);
      const resDiv = document.getElementById('ipo-results');
      if (resDiv) resDiv.classList.add('hidden');

      try {
        const res = await fetch(`/api/ipo/details?symbol=${encodeURIComponent(q)}`);
        const data = await res.json();
        console.log('🚀 [IPO Client] Received IPO data:', data);
        if (data.error && data.found !== false) {
          console.error('❌ [IPO Client] API Error:', data.error);
          alert('IPO error: ' + data.error);
          return;
        }

        const notFoundDiv = document.getElementById('ipo-not-found-alert');
        const listedAlert = document.getElementById('ipo-listed-alert');
        showObservations('ipo-provenance', data.provenance, {
          listing: 'Exchange listing check', cut_off_price: 'Issue price', lot_size: 'Lot size',
          issue_size_cr: 'Total issue', fresh_issue_cr: 'Fresh issue', ofs_cr: 'Offer for sale',
          objects_of_issue: 'Use of proceeds', qoq_financials: 'Restated financials'
        });

        if (data.found === false) {
          if (notFoundDiv) {
            notFoundDiv.classList.remove('hidden');
            const desc = document.getElementById('ipo-not-found-desc');
            if (desc && data.error) desc.innerText = data.error;
          }
          if (listedAlert) listedAlert.classList.add('hidden');
          document.getElementById('ipo-name').innerText = data.name || q;
          const st = document.getElementById('ipo-status');
          if (st) {
            st.innerText = 'Unregistered / Not Found';
            st.className = 'px-2.5 py-0.5 rounded text-[11px] font-bold border bg-slate-800 text-slate-400 border-slate-700';
          }
          document.getElementById('ipo-sector').innerText = 'Unregistered';
          document.getElementById('ipo-exchange').innerText = 'NSE / BSE';
          document.getElementById('ipo-dates').innerText = 'No active DRHP prospectus on file';
          document.getElementById('ipo-band').innerText = 'N/A';
          document.getElementById('ipo-lot').innerText = '--';
          const vb = document.getElementById('ipo-verdict-badge');
          if (vb) {
            vb.innerHTML = '<i class="fa-solid fa-circle-question"></i> NO ACTIVE IPO FOUND';
            vb.className = 'px-3.5 py-1.5 rounded-lg text-xs font-black border flex items-center gap-1.5 bg-slate-800 text-slate-400 border-slate-700';
          }
          document.getElementById('ipo-bidding-rule').innerText = data.bidding_rule || 'No active IPO bidding available';
          document.getElementById('ipo-exit-rule').innerText = 'N/A';
          document.getElementById('ipo-longterm-verdict').innerText = 'Search company in Stock Analysis if already listed.';
          document.getElementById('ipo-gmp').innerText = '--';
          document.getElementById('ipo-gain-pct').innerText = '--';
          document.getElementById('ipo-est-price').innerText = '--';
          document.getElementById('ipo-sub-total').innerText = '--';
          document.getElementById('ipo-qib').innerText = '--';
          document.getElementById('ipo-nii').innerText = '--';
          document.getElementById('ipo-retail').innerText = '--';
          document.getElementById('ipo-size').innerText = '--';
          document.getElementById('ipo-ofs-flag').innerText = '--';
          if (resDiv) resDiv.classList.remove('hidden');
          return;
        }

        if (notFoundDiv) notFoundDiv.classList.add('hidden');

        // Check if already listed
        currentIPOLabeledTicker = data.listed_ticker || (data.is_listed ? `${data.symbol}.NS` : '');
        if (data.is_listed) {
          if (listedAlert) listedAlert.classList.remove('hidden');
          const badge = document.getElementById('ipo-listed-badge');
          if (badge) badge.innerText = currentIPOLabeledTicker || data.symbol;
          const lDate = document.getElementById('ipo-listed-date');
          if (lDate) lDate.innerText = data.listing_date || 'Listed';
          const iPrice = document.getElementById('ipo-listed-issue-price');
          if (iPrice) iPrice.innerText = data.issue_price ? `₹${parseFloat(data.issue_price).toLocaleString('en-IN', {minimumFractionDigits: 2})}` : '--';
          const debut = document.getElementById('ipo-listed-debut');
          if (debut) debut.innerText = data.listing_gain_str || (data.listing_price ? `₹${data.listing_price}` : 'Completed');
          const cmpElem = document.getElementById('ipo-listed-cmp');
          if (cmpElem) {
            cmpElem.innerText = data.cmp ? `₹${parseFloat(data.cmp).toLocaleString('en-IN', {minimumFractionDigits: 2})}` : 'Active on NSE/BSE';
          }
        } else {
          if (listedAlert) listedAlert.classList.add('hidden');
        }

        // Header and badges
        document.getElementById('ipo-name').innerText = data.name || q;
        const st = document.getElementById('ipo-status');
        if (st) {
          st.innerText = data.status || 'Active';
          st.className = `px-2.5 py-0.5 rounded text-[11px] font-bold border animate-pulse ${data.status_class || 'bg-purple-500/20 text-purple-300 border-purple-500/30'}`;
        }
        document.getElementById('ipo-sector').innerText = data.sector || 'IPO';
        document.getElementById('ipo-exchange').innerText = data.exchange || 'NSE / BSE';
        document.getElementById('ipo-dates').innerText = data.dates_summary || (data.issue_period ? `Issue Period: ${data.issue_period}` : '');
        document.getElementById('ipo-band').innerText = data.price_band_str || (data.cut_off_price ? `₹${data.cut_off_price}` : 'Disclosed in RHP / TBA');
        document.getElementById('ipo-lot').innerText = data.lot_size ? `Lot: ${data.lot_size} Shares (Min ₹${parseFloat(data.min_investment || 0).toLocaleString('en-IN')})` : 'Lot Size: Disclosed in RHP / TBA';

        // 4 Action Verdict & Execution Plan Banner
        const vb = document.getElementById('ipo-verdict-badge');
        if (vb) {
          vb.innerHTML = `<i class="fa-solid fa-crown"></i> ${data.action_verdict || 'FLIP ONLY'}`;
          vb.className = `px-3.5 py-1.5 rounded-lg text-xs font-black border flex items-center gap-1.5 ${data.verdict_badge_class || 'bg-amber-500/20 text-amber-300 border-amber-500/40'}`;
        }
        document.getElementById('ipo-bidding-rule').innerText = data.bidding_rule || (data.cut_off_price ? `Bid at Cut-Off (₹${data.cut_off_price})` : 'Bidding details to be notified');
        document.getElementById('ipo-exit-rule').innerText = data.exit_rule || 'Target listing day pop or secondary exit';
        document.getElementById('ipo-longterm-verdict').innerText = data.longterm_reasoning || 'Evaluated by 3-agent committee';

        // Row 1 Highlights
        if (data.is_listed) {
          document.getElementById('ipo-gmp').innerText = 'Closed';
          document.getElementById('ipo-gain-pct').innerText = '(Secondary Trading)';
          document.getElementById('ipo-est-price').innerText = data.cmp ? `₹${parseFloat(data.cmp).toFixed(2)} (CMP)` : (data.listing_price ? `₹${parseFloat(data.listing_price).toFixed(2)} (Debut)` : 'Secondary Market');
        } else {
          const gmpVal = parseFloat(data.gmp || 0);
          document.getElementById('ipo-gmp').innerText = `${gmpVal >= 0 ? '+' : ''}₹${gmpVal.toFixed(2)}`;
          document.getElementById('ipo-gain-pct').innerText = data.listing_gain_str || `(${data.listing_gain_pct}% Est. Gain)`;
          document.getElementById('ipo-est-price').innerText = data.estimated_listing_price ? `₹${parseFloat(data.estimated_listing_price).toFixed(2)}` : '--';
        }

        document.getElementById('ipo-sub-total').innerText = data.subscription_total || '--';
        document.getElementById('ipo-qib').innerText = data.subscription_qib || '--';
        document.getElementById('ipo-nii').innerText = data.subscription_nii || '--';
        document.getElementById('ipo-retail').innerText = data.subscription_retail || '--';

        if (data.issue_size_cr !== null && data.issue_size_cr !== undefined && data.issue_size_cr > 0) {
          document.getElementById('ipo-size').innerText = `₹${parseFloat(data.issue_size_cr).toLocaleString('en-IN', {maximumFractionDigits: 2})} Cr`;
        } else {
          document.getElementById('ipo-size').innerText = 'Disclosed in RHP / TBA';
        }

        // Row 2 Dilution & Objects
        if (data.fresh_pct !== null && data.fresh_pct !== undefined) {
          const issueAmount = amount => amount == null
            ? 'Undisclosed'
            : `₹${Number(amount).toLocaleString('en-IN', {maximumFractionDigits: 2})} Cr`;
          const freshAmount = issueAmount(data.fresh_issue_cr);
          const ofsAmount = issueAmount(data.ofs_cr);
          document.getElementById('ipo-ofs-flag').innerText = `Fresh: ${freshAmount} • OFS: ${ofsAmount} (${data.ofs_pct}%)`;
          document.getElementById('ipo-fresh-bar').style.width = `${data.fresh_pct}%`;
          document.getElementById('ipo-ofs-bar').style.width = `${data.ofs_pct}%`;
          document.getElementById('ipo-fresh-legend').innerText = `${freshAmount} (${data.fresh_pct}%)`;
          document.getElementById('ipo-ofs-legend').innerText = `${ofsAmount} (${data.ofs_pct}%)`;
        } else {
          document.getElementById('ipo-ofs-flag').innerText = 'Prospectus Allocation Split TBA';
          document.getElementById('ipo-fresh-bar').style.width = '0%';
          document.getElementById('ipo-ofs-bar').style.width = '0%';
          document.getElementById('ipo-fresh-legend').innerText = 'Awaiting DRHP / RHP';
          document.getElementById('ipo-ofs-legend').innerText = 'Awaiting DRHP / RHP';
        }

        const ofsWarn = document.getElementById('ipo-ofs-warning');
        if (ofsWarn) {
          if (data.promoter_exit_flag) {
            ofsWarn.innerHTML = `<i class="fa-solid fa-triangle-exclamation"></i> ${data.ofs_pct}% Promoters Selling`;
            ofsWarn.className = "text-amber-400 font-semibold text-[11px]";
          } else if (data.fresh_pct !== null && data.fresh_pct !== undefined) {
            ofsWarn.innerHTML = `<i class="fa-solid fa-circle-check"></i> ${data.fresh_pct}% Fresh Growth Capital`;
            ofsWarn.className = "text-emerald-400 font-semibold text-[11px]";
          } else {
            ofsWarn.innerHTML = '<i class="fa-solid fa-circle-info"></i> Awaiting RHP Allocation';
            ofsWarn.className = "text-slate-400 font-semibold text-[11px]";
          }
        }

        // Objects of the Issue
        const objContainer = document.getElementById('ipo-objects-container');
        if (objContainer) {
          objContainer.innerHTML = '';
          if (data.objects_of_issue && data.objects_of_issue.length > 0) {
            data.objects_of_issue.forEach(obj => {
              const card = document.createElement('div');
              card.className = "p-2.5 rounded-lg bg-slate-950 border border-slate-800/80";
              const amtStr = (obj.amount_cr !== null && obj.amount_cr !== undefined && obj.amount_cr > 0) ? `₹${parseFloat(obj.amount_cr).toLocaleString('en-IN', {maximumFractionDigits: 2})} Cr` : 'General Corporate / TBA';
              card.innerHTML = `
                <div class="text-[10px] text-slate-500 uppercase font-bold">${obj.title}</div>
                <div class="text-xs font-bold text-white mt-0.5">${amtStr}</div>
                <div class="text-[10px] text-teal-400 mt-0.5">${obj.desc}</div>
              `;
              objContainer.appendChild(card);
            });
          } else {
            objContainer.innerHTML = '<div class="col-span-2 p-3 rounded-lg bg-slate-950 border border-slate-800 text-xs text-slate-400 italic flex items-center gap-2"><i class="fa-solid fa-circle-info text-cyan-400"></i> Detailed objects of issue (use of proceeds) awaiting final prospectus disclosure.</div>';
          }
        }

        // Row 3 QoQ Financials Table
        const finTbody = document.getElementById('ipo-financials-tbody');
        if (finTbody) {
          finTbody.innerHTML = '';
          if (data.qoq_financials && data.qoq_financials.length > 0) {
            data.qoq_financials.forEach(row => {
              const tr = document.createElement('tr');
              tr.innerHTML = `
                <td class="py-2.5 px-3 font-semibold text-slate-200">${row.metric}</td>
                <td class="py-2.5 px-3 font-mono text-white">${row.q1_fy25 || '--'}</td>
                <td class="py-2.5 px-3 font-mono text-slate-300">${row.q4_fy24 || '--'}</td>
                <td class="py-2.5 px-3 font-mono text-slate-300">${row.q3_fy24 || '--'}</td>
                <td class="py-2.5 px-3 font-mono text-slate-300">${row.q2_fy24 || '--'}</td>
                <td class="py-2.5 px-3 font-semibold ${row.trend_class || 'text-slate-300'}">${row.trend || '--'}</td>
              `;
              finTbody.appendChild(tr);
            });
          } else {
            finTbody.innerHTML = '<tr><td colspan="6" class="py-4 text-center text-slate-500 italic">Detailed restated financial trajectory awaiting final DRHP/RHP prospectus disclosures</td></tr>';
          }
        }

        // Row 4 Groww-style Pros & Cons
        const prosList = document.getElementById('ipo-pros-list');
        if (prosList) {
          prosList.innerHTML = '';
          (data.pros || []).forEach(pro => {
            const li = document.createElement('li');
            li.className = "flex items-start gap-2";
            li.innerHTML = `<i class="fa-solid fa-circle-check text-emerald-400 mt-0.5 text-xs"></i><span>${pro}</span>`;
            prosList.appendChild(li);
          });
        }

        const consList = document.getElementById('ipo-cons-list');
        if (consList) {
          consList.innerHTML = '';
          (data.cons || []).forEach(con => {
            const li = document.createElement('li');
            li.className = "flex items-start gap-2";
            li.innerHTML = `<i class="fa-solid fa-triangle-exclamation text-rose-400 mt-0.5 text-xs"></i><span>${con}</span>`;
            consList.appendChild(li);
          });
        }

        // Row 5 Peer Table
        const peersTbody = document.getElementById('ipo-peers-tbody');
        if (peersTbody) {
          peersTbody.innerHTML = '';
          if (data.peers && data.peers.length > 0) {
            data.peers.forEach(p => {
              const tr = document.createElement('tr');
              if (p.is_ipo) {
                tr.className = "bg-purple-950/20 font-semibold";
                tr.innerHTML = `
                  <td class="py-2.5 px-3 text-purple-300 flex items-center gap-1.5">
                    <i class="fa-solid fa-star text-amber-400 text-[10px]"></i> ${p.company}
                  </td>
                  <td class="py-2.5 px-3 font-mono text-white">${p.market_cap || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.pe || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-teal-300">${p.ps || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-200">${p.market_share || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.ebitda_margin || '--'}</td>
                  <td class="py-2.5 px-3 text-purple-300 font-semibold">${p.verdict || '--'}</td>
                `;
              } else {
                tr.innerHTML = `
                  <td class="py-2.5 px-3 font-semibold text-slate-200">${p.company}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.market_cap || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.pe || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.ps || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.market_share || '--'}</td>
                  <td class="py-2.5 px-3 font-mono text-slate-300">${p.ebitda_margin || '--'}</td>
                  <td class="py-2.5 px-3 text-emerald-400 font-semibold">${p.verdict || '--'}</td>
                `;
              }
              peersTbody.appendChild(tr);
            });
          } else {
            peersTbody.innerHTML = '<tr><td colspan="7" class="py-4 text-center text-slate-500 italic">No direct listed peers reported in prospectus filings</td></tr>';
          }
        }

        if (resDiv) resDiv.classList.remove('hidden');
      } catch (err) {
        console.error('❌ [IPO Client] Network error:', err);
        alert('Network error loading IPO details: ' + err.message);
      }
    }

    // ==========================================
    // PORTFOLIO CLIENT LOGIC
    // ==========================================
    function addHoldingRow(ticker = '', qty = 10, buyPrice = 1000) {
      const container = document.getElementById('holdings-table-container');
      const row = document.createElement('div');
      row.className = "flex items-center gap-2 holding-row";
      row.innerHTML = `
        <input type="text" placeholder="Ticker (e.g. RELIANCE)" value="${ticker}" class="holding-ticker uppercase flex-1 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white">
        <input type="number" placeholder="Qty" value="${qty}" class="holding-qty w-24 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white">
        <input type="number" placeholder="Buy Price (₹)" value="${buyPrice}" class="holding-price w-32 bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-white">
        <button onclick="this.parentElement.remove()" class="text-slate-500 hover:text-rose-400 p-1.5"><i class="fa-solid fa-trash-can"></i></button>
      `;
      container.appendChild(row);
    }

    function loadSamplePortfolio(preset) {
      const container = document.getElementById('holdings-table-container');
      container.innerHTML = '';
      if (preset === 'growth') {
        addHoldingRow('RELIANCE.NS', 20, 2750);
        addHoldingRow('TCS.NS', 15, 3400);
        addHoldingRow('INFY.NS', 25, 1420);
        addHoldingRow('TATAMOTORS.NS', 50, 680);
      } else {
        addHoldingRow('HDFCBANK.NS', 30, 1600);
        addHoldingRow('ITC.NS', 80, 420);
        addHoldingRow('NTPC.NS', 100, 310);
        addHoldingRow('BHARTIARTL.NS', 25, 1150);
      }
    }

    async function runPortfolioAudit() {
      const rows = document.querySelectorAll('.holding-row');
      const holdings = [];
      rows.forEach(r => {
        const ticker = r.querySelector('.holding-ticker').value.trim();
        const quantity = parseFloat(r.querySelector('.holding-qty').value || 0);
        const buy_price = parseFloat(r.querySelector('.holding-price').value || 0);
        if (ticker && quantity > 0) {
          holdings.push({ ticker, quantity, buy_price });
        }
      });

      if (holdings.length === 0) {
        alert('Please add at least one stock holding.');
        return;
      }

      currentPortfolioHoldings = holdings;
      const cash = parseFloat(document.getElementById('portfolio-cash').value || 0);
      const btn = document.getElementById('btn-run-portfolio');
      btn.disabled = true;
      btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Auditing Portfolio...';

      try {
        const res = await fetch('/api/portfolio/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ holdings, cash }),
        });
        const data = await res.json();
        if (data.error) {
          alert('Portfolio Audit error: ' + data.error);
          btn.disabled = false;
          btn.innerHTML = '<i class="fa-solid fa-play"></i> Run Full Portfolio Audit';
          return;
        }

        const s = data.summary;
        document.getElementById('port-invested').innerText = `₹${s.total_invested.toLocaleString()}`;
        document.getElementById('port-current').innerText = `₹${s.total_current_value.toLocaleString()}`;
        document.getElementById('port-quote-coverage').innerText =
          `${s.cost_basis_estimates || 0} at purchase price due to missing quotes · ${s.stale_quotes || 0} stale quotes`;

        const pnlEl = document.getElementById('port-pnl');
        pnlEl.innerText = `₹${s.total_unrealized_pnl.toLocaleString()} (${s.total_pnl_percent >= 0 ? '+' : ''}${s.total_pnl_percent}%)`;
        pnlEl.className = s.total_unrealized_pnl >= 0 ? "text-xl font-bold text-emerald-400 mt-1" : "text-xl font-bold text-rose-400 mt-1";

        document.getElementById('port-hhi').innerText = s.hhi_index;
        document.getElementById('port-skew-risk').innerText = `${s.skew_status} (${s.skew_risk})`;

        // Populate Table
        const tbody = document.getElementById('portfolio-holdings-tbody');
        tbody.innerHTML = '';
        data.holdings.forEach(h => {
          const tr = document.createElement('tr');
          const pnlColor = h.pnl_percent >= 0 ? 'text-emerald-400' : 'text-rose-400';
          let actionColor = 'bg-slate-800 text-slate-300';
          if (h.recommendation === 'BUY') actionColor = 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30';
          else if (h.recommendation === 'SELL') actionColor = 'bg-rose-500/20 text-rose-300 border border-rose-500/30';

          tr.innerHTML = `
            <td class="py-2.5 px-3 font-semibold text-white">${h.ticker}<div class="text-[10px] text-slate-400">${h.sector}</div></td>
            <td class="py-2.5 px-3">${h.portfolio_weight.toFixed(1)}%</td>
            <td class="py-2.5 px-3 font-bold ${pnlColor}">${h.pnl_percent >= 0 ? '+' : ''}${h.pnl_percent.toFixed(1)}%</td>
            <td class="py-2.5 px-3">${h.price_observation?.status === 'missing' ? 'Unavailable' : '₹' + h.current_price.toLocaleString()}</td>
            <td class="py-2.5 px-3">${h.stock_pe ? h.stock_pe.toFixed(1) : 'N/A'}</td>
            <td class="py-2.5 px-3">${h.industry_pe ? h.industry_pe.toFixed(1) : 'N/A'}</td>
            <td class="py-2.5 px-3">${h.roce ? h.roce.toFixed(1) + '%' : 'N/A'}</td>
            <td class="py-2.5 px-3">${h.sentiment_label} (${h.sentiment_score}/10)</td>
            <td class="py-2.5 px-3"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${actionColor}">${h.recommendation}</span></td>
          `;
          const quote = document.createElement('div');
          quote.className = 'text-[10px] text-slate-400';
          quote.textContent = observationText(h.price_observation);
          if (h.quote?.observed_at) quote.textContent += ` · ${h.quote.observed_at}`;
          if (h.quote?.fallback) quote.textContent += ' · fallback';
          if (h.price_observation?.status === 'missing') quote.textContent += ' (purchase price used for valuation)';
          tr.cells[3].appendChild(quote);
          tbody.appendChild(tr);
        });

        document.getElementById('portfolio-results').classList.remove('hidden');
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-play"></i> Run Full Portfolio Audit';
      } catch (err) {
        alert('Failed to audit portfolio: ' + err);
        btn.disabled = false;
        btn.innerHTML = '<i class="fa-solid fa-play"></i> Run Full Portfolio Audit';
      }
    }

    function exportHoldingsCSV() {
      if (!currentPortfolioHoldings || currentPortfolioHoldings.length === 0) {
        alert('No holdings to export.');
        return;
      }
      let csvContent = "data:text/csv;charset=utf-8,ticker,quantity,buy_price\\n";
      currentPortfolioHoldings.forEach(h => {
        csvContent += `${h.ticker},${h.quantity},${h.buy_price}\\n`;
      });
      const encodedUri = encodeURI(csvContent);
      const link = document.createElement("a");
      link.setAttribute("href", encodedUri);
      link.setAttribute("download", `Tradex_Holdings_${new Date().toISOString().split('T')[0]}.csv`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    }

    // ==========================================
    // SAVED REPORTS MODAL
    // ==========================================
    async function openSavedReportsModal() {
      document.getElementById('modal-saved-reports').classList.remove('hidden');
      const listEl = document.getElementById('saved-reports-list');
      listEl.innerHTML = '<div class="text-center text-slate-500 py-6">Loading reports...</div>';

      try {
        const res = await fetch('/api/reports/list');
        const items = await res.json();
        if (!items || items.length === 0) {
          listEl.innerHTML = '<div class="text-center text-slate-500 py-6">No saved reports found yet.</div>';
          return;
        }

        listEl.innerHTML = '';
        items.forEach(it => {
          const row = document.createElement('div');
          row.className = "flex items-center justify-between p-3 rounded-xl bg-slate-950 border border-slate-800 hover:border-slate-700 transition";
          row.innerHTML = `
            <div>
              <div class="font-bold text-white flex items-center gap-2">
                <span>${it.ticker}</span>
                <span class="text-[10px] text-slate-400 font-normal">${it.timestamp}</span>
              </div>
              <div class="text-[10px] text-slate-500 mono">${it.folder}</div>
            </div>
            <div class="flex items-center space-x-2">
              <a href="/api/reports/saved?folder=${encodeURIComponent(it.folder)}&format=html" target="_blank" class="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs">
                <i class="fa-solid fa-eye"></i> View
              </a>
              <a href="/api/reports/saved?folder=${encodeURIComponent(it.folder)}&format=html&download=1" download class="px-2.5 py-1 rounded bg-teal-600 hover:bg-teal-500 text-white text-xs">
                <i class="fa-solid fa-download"></i> HTML
              </a>
            </div>
          `;
          listEl.appendChild(row);
        });
      } catch (err) {
        listEl.innerHTML = `<div class="text-rose-400 text-center py-4">Failed to load reports: ${err}</div>`;
      }
    }

    function closeSavedReportsModal() {
      document.getElementById('modal-saved-reports').classList.add('hidden');
    }

    function escapeHtml(str) {
      return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }
  </script>
</body>
</html>
""".replace("__DASHBOARD_MARKETS__", json.dumps(MARKETS).replace("<", "\\u003c")).replace(
    "__DEFAULT_MARKET__", json.dumps(DEFAULT_MARKET)
)
