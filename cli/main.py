import os
import sys
from enum import StrEnum
from typing import Annotated

import typer
from rich.markup import escape

from cli.display import console
from cli.models import AnalystType, AssetType
from cli.prompts import filter_analysts_for_asset_type, parse_analysts
from cli.run import run_analysis
from tradingagents.backtest import iter_grid, run_backtest, summarize
from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.llm_clients.signed_in import SIGNED_IN_PROVIDERS
from tradingagents.portfolio import load_portfolio


def _load_book(portfolio: str):
    """The book a run works against: a JSON file, or ``tcbs`` for the TCBS account's holdings."""
    if portfolio.strip().lower() == "tcbs":
        from tradingagents.dataflows.vendors import tcbs

        return tcbs.portfolio()
    return load_portfolio(portfolio)

# prompt_toolkit's win32 output module is importable only on Windows (it asserts
# the platform at import time), so gate on the platform rather than catching the
# failure — that way a genuinely broken prompt_toolkit on Windows still surfaces
# instead of silently disabling the handler below. Off Windows this stays an
# empty tuple, which `except` accepts and never matches (#1138).
if sys.platform == "win32":  # pragma: no cover - platform dependent
    from prompt_toolkit.output.win32 import NoConsoleScreenBufferError

    _NO_CONSOLE_ERRORS: tuple[type[BaseException], ...] = (NoConsoleScreenBufferError,)
else:
    _NO_CONSOLE_ERRORS = ()

app = typer.Typer(
    name="TradingAgents",
    help="TradingAgents CLI: Multi-Agents LLM Financial Trading Framework",
    add_completion=True,  # Enable shell completion
)


@app.callback(invoke_without_command=True)
def analyze(
    ctx: typer.Context,
    checkpoint: bool | None = typer.Option(
        None,
        "--checkpoint/--no-checkpoint",
        help="Enable/disable checkpoint-resume (save state after each node so a "
        "crashed run can resume). Omit to honor TRADINGAGENTS_CHECKPOINT_ENABLED.",
    ),
    clear_checkpoints: bool = typer.Option(
        False,
        "--clear-checkpoints",
        help="Delete all saved checkpoints before running (force fresh start).",
    ),
    portfolio: str = typer.Option(
        None,
        "--portfolio",
        help="JSON file with current holdings and cash, so the trader, risk and "
        "portfolio agents size against your actual position; 'tcbs' reads your TCBS account.",
    ),
    ticker: str = typer.Option(None, "--ticker", help="Ticker to analyze, e.g. NVDA or 0700.HK; skips the prompt"),
    date: str = typer.Option(None, "--date", help="Analysis date, YYYY-MM-DD; skips the prompt"),
    analysts: str = typer.Option(
        None, "--analysts", help="Comma-separated analysts, e.g. market,news; skips the prompt"
    ),
    save: bool | None = typer.Option(
        None, "--save/--no-save", help="Save the report under results_dir without asking"
    ),
    show: bool | None = typer.Option(
        None, "--show/--no-show", help="Show the full report at the end without asking"
    ),
    html: bool | None = typer.Option(
        None, "--html/--no-html",
        help="Save the report as one HTML page too, complete_report.html, without asking (default: yes)",
    ),
    pdf: bool | None = typer.Option(
        None, "--pdf/--no-pdf",
        help="Print the HTML page to complete_report.pdf too (default: with the HTML page; needs Chrome, "
             "Chromium, Edge or WeasyPrint)",
    ),
):
    """Run an analysis. This is what a bare `tradingagents` does.

    Flags answer their questions; with provider, models, depth and language also
    set through TRADINGAGENTS_* variables, the run asks nothing.
    """
    if ctx.invoked_subcommand is not None:
        return
    if clear_checkpoints:
        from tradingagents.graph.checkpointer import clear_all_checkpoints
        n = clear_all_checkpoints(DEFAULT_CONFIG["data_cache_dir"])
        console.print(f"[yellow]Cleared {n} checkpoint(s).[/yellow]")
    portfolio_context = None
    if portfolio:
        try:
            portfolio_context = _load_book(portfolio)
        except ValueError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=1) from None

    try:
        flags = {"ticker": ticker, "date": date, "analysts": analysts, "save": save, "show": show, "html": html,
                 "pdf": pdf}
        run_analysis(checkpoint=checkpoint, portfolio=portfolio_context, flags=flags)
    except _NO_CONSOLE_ERRORS:
        # A terminal with no console buffer cannot host the interactive prompts.
        # Emit one actionable line on stderr instead of a prompt_toolkit
        # traceback; plain text, since rich may not render here either (#1138).
        typer.echo(
            "Error: no Windows console available. The interactive CLI needs a real "
            "console buffer — run it from Windows Terminal, PowerShell, or cmd.exe "
            "rather than a piped or embedded terminal.",
            err=True,
        )
        raise typer.Exit(code=1) from None


@app.command()
def backtest(
    tickers: str = typer.Argument(..., help="Comma-separated tickers, e.g. NVDA,AAPL"),
    start: str = typer.Option(..., "--start", help="First analysis date, YYYY-MM-DD"),
    end: str = typer.Option(..., "--end", help="Last analysis date, YYYY-MM-DD"),
    every: int = typer.Option(7, "--every", help="Days between analysis dates"),
    analysts: str = typer.Option(
        None, "--analysts", help="Comma-separated analysts to run: market, sentiment, news, fundamentals; omit for all the asset type allows"
    ),
    asset_type: str = typer.Option("stock", "--asset-type", help="stock, crypto or futures (VN30F1M, VN30F2611)"),
    portfolio: str = typer.Option(
        None, "--portfolio", help="JSON file with holdings and cash, or 'tcbs', held constant across the grid"
    ),
    run_id: str = typer.Option(
        None, "--run-id", help="Continue an earlier sweep: its cells are skipped and its log reused"
    ),
):
    """Score past decisions over a grid of tickers and dates."""

    try:
        dates = iter_grid(start, end, every)
        book = _load_book(portfolio) if portfolio else None
        kind = AssetType(asset_type.strip().lower())
        # The analysts are named and checked as for an analysis; without a
        # choice, every analyst the asset type allows runs.
        chosen = (parse_analysts(analysts, kind) if analysts
                  else filter_analysts_for_asset_type(list(AnalystType), kind))
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None

    names = [t.strip() for t in tickers.split(",") if t.strip()]
    if not names:
        console.print("[red]No ticker to analyze; pass them comma-separated, e.g. NVDA,AAPL[/red]")
        raise typer.Exit(code=1)

    def show_progress(done, total, ticker, date):
        console.print(f"[dim][{done}/{total}] {ticker} {date}[/dim]")

    kwargs = {"asset_type": kind.value, "portfolio": book, "run_id": run_id, "progress": show_progress,
              "selected_analysts": [a.value for a in chosen]}

    try:
        result = run_backtest(names, dates, DEFAULT_CONFIG, **kwargs)
    except Exception as exc:  # a missing key or an unknown analyst is a setup error
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from None
    console.print(summarize(result).render())
    console.print(f"\nRan {result.cells_run} cells, skipped {result.skipped}. Log: {result.log_path}")
    console.print(f"Continue or settle this sweep: --run-id {result.run_id}")
    for ticker, date, reason in result.failures:
        console.print(f"[yellow]failed:[/yellow] {ticker} {date}: {reason}")
    for ticker, reason in result.settlement_failures:
        console.print(f"[yellow]unsettled:[/yellow] {ticker}: {reason}")


@app.command()
def screen(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    horizon: Annotated[str, typer.Option("--horizon", help="short, long or both: which score orders the table")] = "both",
    top: Annotated[int, typer.Option("--top", help="How many listings to show")] = 10,
    deep: Annotated[int, typer.Option("--deep", help="Run the full analysis for the top N (needs the TRADINGAGENTS_* "
                                                   "settings a run without prompts needs)")] = 0,
    refresh: Annotated[bool, typer.Option("--refresh", help="Read everything again instead of today's cache")] = False,
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="Book for the deep runs: a JSON file or 'tcbs'")] = None,
    as_of: Annotated[str | None, typer.Option("--as-of", help="Score as of this date (YYYY-MM-DD): bars up to it, "
                                                                "statements filed by it, no day quote")] = None,
):
    """Score a basket by momentum and flow (short) and by value and growth (long), with
    numbers alone, to pick the listings worth a full run. Prices and statements from vnstock,
    the day's quote from TCBS when signed in; cached per day."""
    from rich.console import Console
    from rich.table import Table

    from tradingagents import screen as screening

    order = horizon.strip().lower()
    if order not in ("short", "long", "both"):
        console.print("[red]--horizon is short, long or both[/red]")
        raise typer.Exit(code=1)
    key = "combined" if order == "both" else order
    try:
        with console.status(f"Reading {basket.upper()}...") as status:
            rows = screening.run_screen(basket, as_of=as_of, refresh=refresh,
                                        progress=lambda code: status.update(f"Reading {basket.upper()}: {code}"))
    except (ValueError, Exception) as exc:  # noqa: BLE001 — one line, not a traceback, for a failed pass
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    rows = sorted(rows, key=lambda r: (r.get(key) is None, -(r.get(key) or 0)))
    table = Table(title=f"{basket.upper()} screen as of {rows[0].get('as_of', '')}, ordered by {order} "
                        f"(scores are percentiles among the basket)")
    for column, justify in (("#", "right"), ("Symbol", "left"), ("Price", "right"), ("Short", "right"),
                            ("Long", "right"), ("Combined", "right"), ("Why", "left")):
        table.add_column(column, justify=justify)

    def pct(value):
        return "" if value is None else f"{value * 100:.0f}"

    for index, row in enumerate(rows[:top], start=1):
        table.add_row(str(index), f"{row['symbol']}.VN", "" if row.get("price_vnd") is None else f"{row['price_vnd']:,.0f}",
                      pct(row.get("short")), pct(row.get("long")), pct(row.get("combined")), screening.reasons(row))
    Console(file=console.file, width=max(console.width, 150), force_terminal=console.is_terminal).print(table)
    console.print("A score is a percentile among the basket, not a forecast; the deep run is the analysis.")
    if deep <= 0:
        return
    from datetime import date as _date

    book = _load_book(portfolio) if portfolio else None
    for row in rows[:deep]:
        ticker = f"{row['symbol']}.VN"
        console.print(f"\n[bold]Deep run: {ticker}[/bold]")
        run_analysis(checkpoint=None, portfolio=book, flags={
            "ticker": ticker, "date": as_of or _date.today().isoformat(), "analysts": None, "save": True,
            "show": False, "html": True, "pdf": True})


@app.command()
def rank(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    top: Annotated[int, typer.Option("--top", help="How many listings the CIO ranks")] = 10,
    shortlist: Annotated[int, typer.Option("--shortlist", help="How many listings, after the cards, go to the committee")] = 15,
    deep: Annotated[int, typer.Option("--deep", help="Run the analysts and the bull/bear debate for the first N of "
                                                   "the shortlist (each costs about 60% of a full run)")] = 0,
    context: Annotated[bool, typer.Option("--context/--no-context", help="Write the macro and sector briefs first")] = True,
    stance: Annotated[bool, typer.Option("--stance/--no-stance", help="Decide first how much of the capital goes into "
                                                                     "stocks now and when to add (VN-Index trend, breadth)")] = True,
    max_sector: Annotated[float, typer.Option("--max-sector", help="Cap on one sector's share of the weight, in %")] = 35,
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="Holdings to rank against: a JSON file or 'tcbs'")] = None,
    as_of: Annotated[str | None, typer.Option("--as-of", help="Rank as of this date (YYYY-MM-DD), as that day could have")] = None,
    open_page: Annotated[bool | None, typer.Option("--open/--no-open", help="Open the HTML report in a browser "
                                                                            "without asking (default: ask)")] = None,
):
    """Rank a basket: the screen, a card per listing, how much of the capital goes in now and when to
    add the rest, a committee debate on the shortlist and the CIO's top N with weights. With --deep 0 it costs about two or three single-listing runs, and each
    --deep listing adds about 60% of one. Settles earlier rankings once 20 sessions have traded and
    reads their lessons."""
    from rich.table import Table

    from tradingagents import rank as ranking

    try:
        book = _load_book(portfolio) if portfolio else None
    except Exception as exc:  # noqa: BLE001 — a ranking against the wrong book would mislead
        console.print(f"[red]The holdings could not be read: {escape(str(exc))}[/red]\n"
                      "Run again later, or without --portfolio to rank without them.")
        raise typer.Exit(code=1) from None
    try:
        with console.status(f"Ranking {basket.upper()}...") as status:
            result = ranking.run(basket, as_of=as_of, top=top, size=shortlist, deep=deep, context=context, book=book,
                                 max_sector_pct=max_sector, stance=stance, progress=lambda msg: status.update(f"Ranking {basket.upper()}: {msg}"))
    except Exception as exc:  # noqa: BLE001 — one line for a failed pass
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    s = result.stance
    if s is not None:
        console.print(f"[bold]Giải ngân: {s.exposure_pct:g}% cổ phiếu ngay, {100 - s.exposure_pct:g}% tiền mặt[/bold] "
                      f"({s.stance}" + (f"; tối đa {s.target_pct:g}% theo các đợt" if s.tranches else "") + ")")
        for i, t in enumerate(s.tranches, 1):
            console.print(f"  Đợt {i}: +{t.pct:g}% khi {escape(t.trigger)}")
        console.print(f"  Giảm tỷ trọng nếu: {escape(s.reduce_if)}\n")
    if result.decision is None:
        console.print("[red]The CIO's answer could not be read; the debate is in the report.[/red]")
    else:
        table = Table(title=f"{result.basket} top {len(result.decision.picks)} as of {result.as_of}")
        columns = ("#", "Mã", "Ngành", "Tỷ trọng", "Hành động") + (("Khi nào", "Vốn ngay", "Đủ kế hoạch") if s is not None else ()) + (
            "Vùng mua", "Cắt lỗ", "Lý do")
        for column in columns:
            table.add_column(column)
        picks = sorted(result.decision.picks, key=lambda p: p.rank)
        if s is not None:
            now = ranking.allocate(picks, s)
            full = ranking.allocate(picks, s, set(range(1, len(s.tranches) + 1)))
        for p in picks:
            capital = ((("ngay" if ranking.buy_on(p) == 0 else f"đợt {ranking.buy_on(p)}"), f"{now[p.symbol]:.1f}%",
                        f"{full[p.symbol]:.1f}%") if s is not None else ())
            table.add_row(str(p.rank), p.symbol, ranking.sector(p.symbol), f"{p.weight_pct:g}%",
                          ranking.ACTION_VI[p.action], *capital, p.entry_zone,
                          p.stop, p.reason)
        console.print(table)
        console.print(escape(result.decision.summary))
    if result.html_path:
        console.print(f"\n[green]HTML report:[/green] {result.html_path}")
    if result.report_path:
        console.print(f"[green]Markdown:[/green] {result.report_path}")
    # Asked only at a terminal: a scheduled run has no one to answer.
    if result.html_path and open_page is not False and (open_page or sys.stdin.isatty()):
        from cli.run import _open_page

        _open_page(result.html_path, ask=open_page is None)
    for failure in result.failures:
        console.print(f"[yellow]not completed:[/yellow] {escape(failure)}")


@app.command(name="rank-watch")
def rank_watch(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    as_of: Annotated[str | None, typer.Option("--as-of", help="Check as of this date (YYYY-MM-DD); today by default")] = None,
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="Compare with the real account ('tcbs' or a JSON "
                                                                     "file) and list the orders that bring it to the plan")] = None,
):
    """Check the latest ranking's buying plan against the index closes since: which tranches have
    triggered, whether the cut has, and how much of the capital the plan has in stocks today. No model
    runs; schedule it daily (cron) after the close."""
    from tradingagents import rank as ranking
    from tradingagents.dataflows.config import get_config

    try:
        result = ranking.watch(get_config(), basket, today=as_of)
    except Exception as exc:  # noqa: BLE001 — one line for a failed check
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    if result is None:
        console.print(f"The latest ranking of {basket.upper()} has no buying plan (none yet, or made with --no-stance); run `tradingagents rank {basket.upper()}`.")
        raise typer.Exit(code=1)
    _print_watch(result)
    if portfolio:
        try:
            book = _load_book(portfolio)
        except Exception as exc:  # noqa: BLE001 — the plan above still stands
            console.print(f"\n[yellow]The account could not be read, so no orders are listed: {escape(str(exc))}[/yellow]")
            raise typer.Exit(code=1) from None
        from tradingagents import daily

        plan = ranking.rebalance(result, book)
        _print_orders(plan, daily.guard_real(get_config(), basket, plan, result.today))


def _trigger_status(t) -> str:
    """A trigger's state in a few words: met, how far from its level, or not checkable."""
    if t.hit:
        return f"[green]đạt ngày {t.hit}[/green]"
    if not t.checkable:
        return "[yellow]tự kiểm tra[/yellow]"
    parts = []
    if t.rule is not None:
        parts.append("không đọc được chỉ số" if t.last_close is None
                     else f"{t.rule.index} {t.last_close:,.2f}, cách {t.distance:+.1%}")
    if t.breadth_rules:
        if t.breadth_now is None:
            parts.append("chưa có số liệu độ rộng: chạy `tradingagents evening`")
        else:
            parts += [f"{b.measure} hiện {b.value(t.breadth_now):.0f}%" for b in t.breadth_rules
                      if b.value(t.breadth_now) is not None]
    return "chưa đạt (" + "; ".join(parts) + ")"


def _print_watch(result) -> None:
    """The plan: its triggers and their state, the exposure today, and each pick's share."""
    from rich.table import Table

    from tradingagents import rank as ranking

    s = result.stance
    console.print(f"[bold]Kế hoạch từ xếp hạng {result.basket} ngày {result.ranked_on}[/bold] ({s.stance}): "
                  f"{s.exposure_pct:g}% cổ phiếu ngay, tối đa {s.target_pct:g}%")
    table = Table()
    for column in ("Đợt", "Thay đổi", "Điều kiện", "Kiểm tra theo", "Trạng thái"):
        table.add_column(column)
    for t in result.triggers:
        table.add_row("Giảm" if t.label == "cut" else t.label, t.change, escape(t.trigger),
                      "; ".join(([t.rule.describe()] if t.rule else []) + [b.describe() for b in t.breadth_rules]) or "-",
                      _trigger_status(t))
    console.print(table)
    console.print(f"[bold]Theo kế hoạch, hôm nay ({result.today}) giữ {result.exposure_pct:g}% vốn bằng cổ phiếu, "
                  f"{100 - result.exposure_pct:g}% tiền mặt.[/bold]")
    if result.picks:
        met = {int(t.label) for t in result.triggers if t.hit and t.label != "cut"}
        picks = Table(title="Danh mục theo kế hoạch hôm nay")
        for column in ("#", "Mã", "Hành động", "Khi nào", "% vốn hôm nay", "Vùng mua", "Cắt lỗ"):
            picks.add_column(column)
        for p in result.picks:
            k = ranking.buy_on(p)
            when = "ngay" if k == 0 else (f"đợt {k} [green](đã đạt)[/green]" if k in met else f"đợt {k} (chờ)")
            share = result.holdings.get(p["symbol"], 0.0)
            picks.add_row(str(p["rank"]), p["symbol"], ranking.ACTION_VI[ranking.action(p)], when,
                          f"{share:.1f}%" if share else "-",
                          escape(str(p.get("entry_zone", ""))), escape(str(p.get("stop", ""))))
        console.print(picks)


_SIDE_VI = {"buy": "[green]MUA[/green]", "sell": "[red]BÁN[/red]", "": "giữ nguyên"}
def _vi(text: str) -> str:
    from tradingagents.daily import vi

    return vi(text)


def _guard_cell(d) -> str:
    from tradingagents.daily import guard_text

    if d is None:
        return "-"
    color = {"accepted": "green", "reduced": "yellow", "blocked": "red"}[d.status]
    return f"[{color}]{escape(guard_text(d))}[/{color}]"


def _print_orders(plan, decisions=None) -> None:
    """The account against the plan, the orders that close the gap, and what the risk guard lets through."""
    from rich.table import Table

    by = {(d.proposal.symbol, d.proposal.side): d for d in decisions or []}
    table = Table(title="Tài khoản thật so với kế hoạch")
    columns = ("Mã", "Kế hoạch", "Đang có", "% vốn thật", "% mục tiêu", "Lệnh", "Số lượng", "Giá") + (
        ("Rủi ro",) if decisions is not None else ()) + ("Ghi chú",)
    for column in columns:
        table.add_column(column)
    for o in plan.orders:
        lots = [f"{o.shares:,}"] if o.shares else []
        qty = " + ".join(lots + ([f"{o.odd} lẻ"] if o.odd else [])) if o.side else "-"
        risk = ((_guard_cell(by.get((o.symbol, o.side))) if o.side else "-",) if decisions is not None else ())
        table.add_row(o.symbol, _vi(o.plan), f"{o.held:,.0f}", f"{o.held_pct:.1f}%", f"{o.target_pct:.1f}%",
                      _SIDE_VI[o.side], qty, "-" if o.price is None else f"{o.price:,.0f}", *risk,
                      escape(_vi("; ".join(o.notes))))
    console.print(table)
    after = plan.cash + plan.sells - plan.buys
    console.print(f"Tổng tài sản {plan.capital:,.0f} VND, tiền mặt {plan.cash:,.0f}. Bán {plan.sells:,.0f}, "
                  f"mua {plan.buys:,.0f}; tiền mặt sau lệnh khoảng {after:,.0f} VND.")
    if after < 0:
        console.print("[yellow]Tiền mặt không đủ cho mọi lệnh mua: bán trước, hoặc mua theo thứ tự ưu tiên.[/yellow]")
    if plan.unpriced:
        console.print(f"[yellow]Không lấy được giá: {', '.join(plan.unpriced)}; tổng tài sản chưa tính các mã này.[/yellow]")
    console.print("[dim]Lô chẵn 100 cổ; phần lẻ đặt ở bảng lô lẻ. Giá là giá khớp gần nhất, chưa phải giá đặt lệnh.[/dim]")


def _book_or_none(portfolio: str | None):
    """The account, or None with a warning when it cannot be read (the plan still prints)."""
    if not portfolio:
        return None
    try:
        return _load_book(portfolio)
    except Exception as exc:  # noqa: BLE001 — the plan and the record go on without it
        console.print(f"[yellow]The account could not be read, so it is left out: {escape(str(exc))}[/yellow]\n")
        return None


def _pct_or_na(value) -> str:
    return "n/a" if value is None else f"{value:+.1%}"


def _tcbs_matches(portfolio: str | None, as_of: str | None):
    """TCBS's reader of the day's matched trades when the account is TCBS's and the day is today
    (TCBS keeps only the current day's); None otherwise."""
    from datetime import date as _date

    if not portfolio or portfolio.strip().lower() != "tcbs" or (as_of and as_of != _date.today().isoformat()):
        return None
    from tradingagents.dataflows.vendors import tcbs

    return tcbs.all_matches


@app.command()
def executions(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    days: Annotated[int, typer.Option("--days", help="How many recorded days of executions to list")] = 5,
    capture: Annotated[bool, typer.Option("--capture", help="First read today's executions from TCBS into the journal "
                                                            "(run it every few minutes in the session)")] = False,
    quiet: Annotated[bool, typer.Option("--quiet", help="With --capture, print one line and stop (for cron)")] = False,
):
    """The real executions kept in the journal, and the odd-lot fills measured against the main board:
    how far past the limit the board traded before each filled, how long it took, and the
    `paper_odd_ticks` they suggest for the paper account. TCBS keeps a day's executions for the
    day only: capture them during the session with --capture."""
    from datetime import date as _date

    from rich.table import Table

    from tradingagents import executions as ex
    from tradingagents.dataflows.config import get_config
    from tradingagents.dataflows.vendors import tcbs

    config = get_config()
    if capture:
        today = _date.today().isoformat()
        try:
            kept, added = ex.capture(config, basket, today, tcbs.all_matches)
        except Exception as exc:  # noqa: BLE001 — one line for a failed read
            console.print(f"[red]Executions could not be read: {escape(str(exc))}[/red]")
            raise typer.Exit(code=1) from None
        console.print(f"{today}: {added} new execution(s), {len(kept)} kept for the day.")
        if quiet:
            return
    rows = ex.recorded(config, basket)
    if not rows:
        console.print("No execution recorded yet: run `tradingagents evening VN30 --portfolio tcbs` after a session "
                      "in which you traded (TCBS keeps the day's executions only until its overnight processing).")
        return
    shown = sorted({d for d, _m in rows})[-days:]
    table = Table(title=f"Lệnh khớp thật ({', '.join(shown)})")
    for column in ("Ngày", "Giờ", "Mã", "Lệnh", "Đặt", "Giá đặt", "Khớp", "Giá khớp"):
        table.add_column(column)
    for d, m in rows:
        if d in shown:
            table.add_row(d, m.get("time", ""), m["symbol"], _SIDE_VI.get(m["side"], m["side"]),
                          f"{m.get('order_shares') or 0:,.0f}", f"{m.get('order_price') or 0:,.0f}",
                          f"{m.get('shares') or 0:,.0f}", f"{m.get('price') or 0:,.0f}")
    console.print(table)
    with console.status("Measuring the odd-lot fills against the minute bars..."):
        cal = ex.calibrate(config, basket)
    if not cal["samples"]:
        console.print("No odd-lot fill to measure yet.")
        return
    table = Table(title="Lô lẻ: khớp thật so với bảng chính")
    for column in ("Ngày", "Mã", "Lệnh", "Giá đặt", "Giá khớp", "Bảng chính chạm giá", "Khớp lúc", "Trễ (phút)",
                   "Vượt giá (bước)"):
        table.add_column(column)
    for r in cal["measured"]:
        table.add_row(r["day"], r["symbol"], _SIDE_VI.get(r["side"], r["side"]), f"{r['limit']:,.0f}", f"{r['price']:,.0f}",
                      r["touched"] or "chưa chạm", r["time"], "-" if r["delay"] is None else str(r["delay"]),
                      "-" if r["ticks_beyond"] is None else str(r["ticks_beyond"]))
    console.print(table)
    at_limit = "n/a" if cal["at_limit"] is None else f"{cal['at_limit']:.0%}"
    console.print(f"{cal['samples']} lần khớp lô lẻ: vượt giá trung vị {cal['median_ticks_beyond']} bước, trễ trung vị "
                  f"{cal['median_delay']} phút, khớp đúng giá đặt {at_limit}.")
    if cal["suggested_odd_ticks"] is None:
        console.print(f"[dim]Cần ít nhất {ex.MIN_SAMPLES} lần khớp lô lẻ để gợi ý tham số cho tài khoản giả lập.[/dim]")
    else:
        console.print(f"[bold]Gợi ý:[/bold] đặt `paper_odd_ticks` = {cal['suggested_odd_ticks']} trong cấu hình "
                      f"(hiện {config.get('paper_odd_ticks') or 1}).")


def _print_paper_orders(decisions) -> None:
    """The paper account's orders for the session, as the risk guard let them through."""
    from rich.table import Table

    table = Table(title="Tài khoản giả lập: lệnh cho phiên hôm nay")
    for column in ("Mã", "Lệnh", "Đề xuất", "Được đặt", "Rủi ro"):
        table.add_column(column)
    for d in decisions:
        table.add_row(d.proposal.symbol, _SIDE_VI[d.proposal.side], f"{d.proposal.shares:,}",
                      f"{d.shares:,}" if d.ok else "-", _guard_cell(d))
    console.print(table)


def _print_paper(p) -> None:
    """The paper account after the day's fills."""
    from tradingagents.daily import paper_evening_markdown

    console.print("[bold]Tài khoản giả lập[/bold]")
    console.print(escape(paper_evening_markdown(p)) + "\n")


db_app = typer.Typer(help="The SQLite warehouse built from the journal, the paper account and the rankings.")
app.add_typer(db_app, name="db")


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.4g}"
    return f"{v:,}" if isinstance(v, int) and abs(v) >= 10_000 else str(v)


def _print_rows(columns, rows, title: str | None = None, limit: int = 200) -> None:
    from rich.table import Table

    table = Table(title=title)
    for c in columns:
        table.add_column(str(c))
    for row in rows[:limit]:
        table.add_row(*[_cell(v) for v in row])
    console.print(table)
    if len(rows) > limit:
        console.print(f"[dim]{len(rows) - limit} more rows not shown.[/dim]")


@db_app.command("rebuild")
def db_rebuild(basket: Annotated[str, typer.Option("--basket", help="VN30")] = "VN30"):
    """Build the warehouse again from the records (the JSON files stay the source)."""
    from tradingagents import warehouse
    from tradingagents.dataflows.config import get_config

    counts = warehouse.rebuild(get_config(), basket)
    console.print(f"Warehouse at {warehouse.db_path(get_config())}:")
    _print_rows(["Bảng", "Số dòng"], sorted(counts.items()))


@db_app.command("sql")
def db_sql(statement: Annotated[str, typer.Argument(help="A read-only SQL query, e.g. \"SELECT * FROM v_equity\"")]):
    """Run a read-only SQL query on the warehouse."""
    from tradingagents import warehouse
    from tradingagents.dataflows.config import get_config

    try:
        columns, rows = warehouse.query(get_config(), statement)
    except Exception as exc:  # noqa: BLE001 — one line for a bad query
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    _print_rows(columns, rows)


@db_app.command("summary")
def db_summary(basket: Annotated[str, typer.Option("--basket", help="VN30")] = "VN30"):
    """The real account, the paper account and the VN30 since they started; what the guard did;
    the paper fills and their fees; the real executions."""
    from tradingagents import warehouse
    from tradingagents.dataflows.config import get_config

    config = get_config()
    warehouse.sync(config, basket)
    q = lambda sql: warehouse.query(config, sql, (basket.upper(),))  # noqa: E731
    _print_rows(*q("""SELECT account, MIN(day) AS since, MAX(day) AS last, COUNT(*) AS evenings,
                      (SELECT capital FROM v_equity v WHERE v.basket = e.basket AND v.account = e.account
                       ORDER BY day DESC LIMIT 1) AS capital,
                      ROUND(100 * (SELECT return_since_start FROM v_equity v WHERE v.basket = e.basket
                       AND v.account = e.account ORDER BY day DESC LIMIT 1), 2) AS "return %",
                      ROUND(100 * (SELECT vn30_since_start FROM v_equity v WHERE v.basket = e.basket
                       AND v.account = e.account ORDER BY day DESC LIMIT 1), 2) AS "vn30 %"
               FROM equity_daily e WHERE basket = ? GROUP BY account"""), title="Tài khoản so với VN30")
    _print_rows(*q("""SELECT account, status, COUNT(*) AS orders FROM guard_decisions WHERE basket = ?
               GROUP BY account, status ORDER BY account, status"""), title="Lớp rủi ro")
    _print_rows(*q("""SELECT COUNT(*) AS fills, SUM(shares * price) AS value, SUM(fees) AS fees,
                      SUM(source = 'minutes') AS on_minutes FROM paper_trades WHERE basket = ?"""), title="Khớp lệnh giả lập")
    _print_rows(*q("""SELECT COUNT(*) AS executions, SUM(order_shares < 100) AS odd_lot, MIN(day) AS since
               FROM executions WHERE basket = ?"""), title="Lệnh khớp thật")


@app.command()
def housekeeping(
    reports_days: Annotated[int, typer.Option("--reports-days", help="Delete HTML report pages older than this")] = 60,
    cache_days: Annotated[int, typer.Option("--cache-days", help="Delete cached data older than this")] = 30,
    yes: Annotated[bool, typer.Option("--yes", help="Delete them; without it, only list what would go")] = False,
):
    """Clear what can be rebuilt: old HTML report pages (their markdown stays in final_reports for
    DocGraph) and old cached data. Lists them first; --yes deletes them."""
    from tradingagents import upkeep
    from tradingagents.dataflows.config import get_config

    found = upkeep.housekeeping(get_config(), reports_days, cache_days, apply=yes)
    total = sum(b for _p, b in found)
    for path, size in found[:30]:
        console.print(f"  {path}  [dim]({size / 1e6:.1f} MB)[/dim]")
    if len(found) > 30:
        console.print(f"  [dim]... and {len(found) - 30} more[/dim]")
    verb = "Deleted" if yes else "Would delete"
    console.print(f"{verb} {len(found)} item(s), {total / 1e6:.1f} MB." + ("" if yes or not found else " Run with --yes to delete them."))


@app.command()
def backup(dest: Annotated[str, typer.Option("--dest", help="The folder to write the backup into, e.g. an external disk")]):
    """Back up what cannot be rebuilt (journal, paper account, rankings, run logs, final reports, research
    notes, memory log, warehouse) into one dated .tar.gz. The TCBS sign-in and the cache are left out."""
    from tradingagents import upkeep
    from tradingagents.dataflows.config import get_config

    path = upkeep.backup(get_config(), dest)
    console.print(f"Backup written: {path} ({path.stat().st_size / 1e6:.1f} MB)")


paper_app = typer.Typer(help="A paper account that carries out the plan at real prices, with no money at risk.")
app.add_typer(paper_app, name="paper")


@paper_app.command("start")
def paper_start(
    capital: Annotated[float, typer.Option("--capital", help="Starting cash in VND")] = 10_000_000,
    basket: Annotated[str, typer.Option("--basket", help="The basket whose plan it follows")] = "VN30",
    replace: Annotated[bool, typer.Option("--replace", help="Start again, dropping the existing paper account")] = False,
):
    """Open the paper account. From then on `morning` places the plan's orders on it through the risk
    guard and `evening` fills them on the day's bars, with fees, the sales tax and T+2."""
    from tradingagents import paper
    from tradingagents.dataflows.config import get_config

    try:
        state = paper.start(get_config(), basket, capital, replace=replace)
    except FileExistsError as exc:
        console.print(f"[yellow]{escape(str(exc))}[/yellow] (use --replace)")
        raise typer.Exit(code=1) from None
    console.print(f"Paper account for {state['basket']} opened on {state['started']} with {capital:,.0f} VND. "
                  "Run `tradingagents morning` before the session and `tradingagents evening` after it.")


@paper_app.command("status")
def paper_status(basket: Annotated[str, typer.Option("--basket", help="VN30")] = "VN30"):
    """The paper account: equity and return against the VN30, its worst fall, positions and fills."""
    from rich.table import Table

    from tradingagents import paper
    from tradingagents.daily import paper_evening_markdown
    from tradingagents.dataflows.config import get_config

    state = paper.load(get_config(), basket)
    if state is None:
        console.print(f"No paper account for {basket.upper()}; run `tradingagents paper start`.")
        raise typer.Exit(code=1)
    console.print(escape(paper_evening_markdown(paper.summary(state))))
    table = Table(title="Vị thế giả lập")
    for column in ("Mã", "Số lượng", "Giá vốn", "Bán được (T+2)"):
        table.add_column(column)
    from datetime import date as _date

    today = _date.today().isoformat()
    for symbol, shares in sorted(paper._shares(state).items()):
        table.add_row(symbol, f"{shares:,.0f}", f"{paper._cost(state, symbol):,.0f}",
                      f"{paper.sellable(state, symbol, today):,.0f}")
    console.print(table)
    fees = sum(t["fees"] for t in state["trades"])
    console.print(f"{len(state['trades'])} lệnh khớp, phí và thuế {fees:,.0f} VND; "
                  f"{len(state['pending'])} lệnh đang chờ phiên.")


@app.command()
def collect(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="Also collect the listings held: 'tcbs' or a JSON file")] = None,
    symbols: Annotated[str | None, typer.Option("--symbols", help="Only these listings, comma-separated")] = None,
    backfill: Annotated[bool, typer.Option("--backfill", help="Walk the minute bars back as far as TCBS serves (many requests)")] = False,
    rate: Annotated[float, typer.Option("--rate", help="Requests a second; TCBS asks for under ten")] = 3.0,
    show: Annotated[bool, typer.Option("--status", help="Only show what is collected")] = False,
):
    """Keep the day's one-minute bars and trade tapes in their own SQLite file. Run it after the close:
    TCBS serves a tape for the current day only. Paced, and safe to run again: it carries on where it stopped."""
    from tradingagents import collect as collector
    from tradingagents.dataflows.config import get_config

    config = get_config()
    if not show:
        if symbols:
            codes = [s.strip().upper() for s in symbols.split(",") if s.strip()]
        else:
            from tradingagents.dataflows.vendors import tcbs
            from tradingagents.rank import held_codes

            try:
                codes = [r["symbol"] for r in tcbs.list_symbols(basket)]
            except Exception as exc:  # noqa: BLE001 — one line for a failed start
                console.print(f"[red]The basket could not be read: {escape(str(exc))}[/red]")
                raise typer.Exit(code=1) from None
            codes += [c for c in held_codes(_book_or_none(portfolio)) if c not in codes]
        try:
            with console.status("Collecting...") as status:
                result = collector.run(config, codes, backfill=backfill, rate=rate,
                                       progress=lambda msg: status.update(f"Collecting {msg}"))
        except ValueError as exc:
            console.print(f"[yellow]{escape(str(exc))}[/yellow]")
            raise typer.Exit(code=1) from None
        words = {"ok": "đã lưu", "already": "đã có từ trước", "empty": "không có dữ liệu", "mismatch": "lệch khối lượng, không lưu",
                 "no_bars": "không có nến"}
        console.print(f"{result.symbols} mã, ngày {', '.join(sorted(result.days)) or '-'}: thêm {result.bars_added:,} nến, "
                      f"{result.tick_rows:,} lệnh khớp; {result.requests:,} request trong {result.seconds / 60:.1f} phút"
                      + (f", {result.retries} lần thử lại" if result.retries else "") + ".")
        for key, listed in result.statuses.items():
            console.print(f"  Từng lệnh khớp, {words.get(key, key)}: {len(listed)} mã"
                          + (f" ({', '.join(listed)})" if key in ("mismatch", "empty", "no_bars") else ""))
        if result.stopped:
            console.print(f"[red]Đã dừng vì TCBS từ chối: {escape(result.stopped)}. Chạy lại sau để làm tiếp.[/red]")
    _print_rows(["Ngày", "Mã có nến", "Số nến", "Mã có từng lệnh khớp", "Số lệnh khớp", "Lệch khối lượng"],
                collector.status(config), title="Dữ liệu đã thu thập")
    if collector.db_path(config).exists():
        console.print(f"[dim]{collector.db_path(config)} ({collector.db_path(config).stat().st_size / 1e6:.1f} MB)[/dim]")


def _print_service(s) -> None:
    label = {"docgraph": "DocGraph", "telegram": "Bot Telegram"}[s.name]
    note = {"not running": "chưa chạy", "stopped": "đã tắt", "was not started by `up`": "không do `up` bật"}.get(s.note, s.note)
    if s.running:
        console.print(f"[green]{label}: đang chạy[/green] (pid {s.pid}){escape(' ' + note) if note else ''}")
    elif s.foreign:
        console.print(f"[yellow]{label}: đang chạy, nhưng do nơi khác bật[/yellow]; `down` sẽ không tắt nó ({escape(s.note)})")
    else:
        console.print(f"{label}: {escape(note)}")


def _print_status(config) -> None:
    from tradingagents import services

    _print_service(services.docgraph_state(config))
    _print_service(services.telegram_state(config))
    signed_in, left = services.tcbs_expiry()
    left = {"not signed in": "chưa đăng nhập", "expired": "đã hết hạn"}.get(left, left.replace(" left", " còn lại"))
    console.print(f"TCBS: {left}" if signed_in else f"[yellow]TCBS: {left}[/yellow]; chạy `tradingagents login tcbs`")
    free, low = services.free_disk(config)
    text = f"Ổ đĩa: còn {free / 1e9:.1f} GB"
    console.print(f"[yellow]{text}[/yellow]" if low else text)
    console.print(f"Log: {services.services_dir(config)}")


@app.command()
def up(
    telegram_bot: Annotated[bool, typer.Option("--telegram", help="Start the Telegram bot too")] = False,
    basket: Annotated[str, typer.Option("--basket", help="VN30")] = "VN30",
    portfolio: Annotated[str, typer.Option("--portfolio", help="The bot's account: 'tcbs' or a JSON file")] = "tcbs",
):
    """Start the DocGraph server, and with --telegram the bot, apart from this terminal. Nothing else: the
    routines stay yours to run."""
    from tradingagents import services
    from tradingagents.dataflows.config import get_config

    config = get_config()
    console.print("Đang bật DocGraph (có thể mất tới 90 giây)...")
    _print_service(services.start_docgraph(config))
    if telegram_bot:
        _print_service(services.start_telegram(config, basket.upper(), portfolio.strip().lower()))
    console.print()
    _print_status(config)


@app.command()
def down():
    """Stop what `up` started. A DocGraph started elsewhere keeps running."""
    from tradingagents import services
    from tradingagents.dataflows.config import get_config

    config = get_config()
    for name in ("telegram", "docgraph"):
        _print_service(services.stop(config, name))


@app.command()
def status():
    """DocGraph, the bot, how long the TCBS sign-in has left and the free disk. It starts nothing."""
    from tradingagents.dataflows.config import get_config

    _print_status(get_config())


@app.command()
def telegram(
    basket: Annotated[str, typer.Option("--basket", help="VN30")] = "VN30",
    portfolio: Annotated[str, typer.Option("--portfolio", help="The account: 'tcbs' or a JSON file")] = "tcbs",
):
    """Run the Telegram bot on this machine until stopped: ask for scans, plans and reports in the chat. Needs
    TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_USERS in .env. It reads and reports; it cannot place an order."""
    import os

    from tradingagents import telegram_bot as tg
    from tradingagents.dataflows.config import get_config

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        console.print("Set TELEGRAM_BOT_TOKEN in .env: create a bot with @BotFather on Telegram.")
        raise typer.Exit(code=1)
    allowed = tg.allowed_users()
    bot = tg.Bot(token, tg.Commands(get_config(), basket.upper(), portfolio.strip().lower()), allowed)
    if allowed:
        console.print(f"Bot running for {len(allowed)} user(s). Ctrl-C to stop.")
    else:
        console.print("[yellow]TELEGRAM_ALLOWED_USERS is not set: the bot only tells a sender their id. Message it, "
                      "add the id to .env, and run this again.[/yellow]")
    try:
        bot.run()
    except KeyboardInterrupt:
        console.print("Bot stopped.")


def _print_scan(result) -> None:
    """One scan: the market, each listing against its levels, the alerts, whether to re-plan."""
    from rich.table import Table

    from tradingagents.scan import LEVEL_VI

    money = lambda v: "-" if v is None else f"{v:,.0f}"  # noqa: E731
    pct = lambda v: "-" if v is None else f"{v:+.1%}"  # noqa: E731
    market = "; ".join(f"{k} {v['last']:,.2f} ({pct(v['change'])})" for k, v in result.indices.items())
    w = result.width
    breadth = (f"; rổ: {w['up']:.0%} tăng, {w['down']:.0%} giảm, khối ngoại {pct(w['foreign_net'])} khối lượng" if w else "")
    console.print(f"\n[bold]Quét {result.day} {result.at}[/bold]: {market}{breadth}")
    table = Table()
    for column in ("Mã", "Vai trò", "Giá", "Hôm nay", "Thấp-Cao", "Cắt lỗ", "Chốt lời", "Vùng mua", "Lãi/lỗ"):
        table.add_column(column)
    for r in result.rows:
        if r["price"] is None:
            table.add_row(r["symbol"], r["role"], "?", *["-"] * 6)
            continue
        table.add_row(r["symbol"], r["role"], money(r["price"]), pct(r["change"]), f"{money(r['low'])}-{money(r['high'])}",
                      money(r["stop"]), money(r["take_profit"]),
                      f"{min(r['zone']):,.0f}-{max(r['zone']):,.0f}" if len(r["zone"]) == 2 else "-", pct(r["profit"]))
    console.print(table)
    color = {"action": "red", "watch": "yellow", "info": "dim"}
    for a in result.alerts:
        mark = "[bold]MỚI[/bold] " if a.new else ""
        console.print(f"  [{color[a.level]}]{LEVEL_VI[a.level]}[/{color[a.level]}] {mark}{a.symbol}: {escape(a.message)}")
    if not result.alerts:
        console.print("  [green]Không có gì cần chú ý.[/green]")
    if result.replan:
        console.print(f"[bold yellow]Có thể cần xếp hạng lại:[/bold yellow] {escape('; '.join(result.replan))}. Xem lại sau "
                      f"phiên, hoặc chạy `tradingagents rank {result.basket} --portfolio tcbs` nếu không thể chờ.")
    if result.executions_added:
        console.print(f"Đã lưu thêm {result.executions_added} lệnh khớp thật.")
    for a in result.news:
        console.print(f"  [bold]Tin {a.symbol}[/bold]: {escape(a.headline)}. {escape(a.why)}")
    if result.review is not None:
        _print_review(result.review, result.review_holdings)
    if any(a.new and a.level == "action" for a in result.alerts):
        console.bell()


@app.command()
def scan(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="The account: 'tcbs' or a JSON file")] = None,
    review: Annotated[bool, typer.Option("--review", help="Also read the news and review the holdings on what the scan "
                                                          "found (quick model calls)")] = False,
    every: Annotated[int, typer.Option("--every", help="Scan again every N minutes until 15:00; 0 scans once")] = 0,
):
    """In the session: live prices against the plan's and the holdings' levels, what is new since the last
    scan, and whether a new ranking may be due. Calls no model without --review, and never changes the plan.
    With --portfolio tcbs each scan also captures the day's executions."""
    import time

    from tradingagents import rank as ranking, scan as scanner
    from tradingagents.dataflows.config import get_config

    config = get_config()
    capture = _tcbs_matches(portfolio, None)
    try:
        while True:
            try:
                result = scanner.run(config, basket, _book_or_none(portfolio), review=review, capture=capture)
            except Exception as exc:  # noqa: BLE001 — one line for a failed scan; a loop tries again
                console.print(f"[red]The scan failed: {escape(str(exc))}[/red]")
                if not every:
                    raise typer.Exit(code=1) from None
            else:
                _print_scan(result)
            if not every or not ranking.session_open(ranking.hanoi_now().date().isoformat()):
                return
            time.sleep(every * 60)
    except KeyboardInterrupt:
        console.print("Scan stopped.")


def _print_review(review, holdings) -> None:
    """The strategy for each listing held."""
    from rich.table import Table

    from tradingagents.daily import HOLDING_VI

    facts = {h["symbol"]: h for h in holdings}
    money = lambda v: "-" if v is None else f"{v:,.0f}"  # noqa: E731
    table = Table(title="Chiến lược mã đang giữ")
    for column in ("Mã", "Giá vốn", "Giá", "Lãi/lỗ", "% vốn", "Hành động", "Cắt lỗ", "Chốt lời", "Vùng mua thêm"):
        table.add_column(column)
    for p in review.positions:
        h = facts.get(p.symbol.upper(), {})
        zone = f"{money(p.add_low)}-{money(p.add_high)}" if p.add_low or p.add_high else "-"
        table.add_row(p.symbol, money(h.get("cost")), money(h.get("price")),
                      "-" if h.get("profit") is None else f"{h['profit']:+.1%}",
                      "-" if h.get("weight") is None else f"{h['weight']:.1f}%",
                      f"[bold]{HOLDING_VI[p.action]}[/bold] ({p.conviction}/5)", money(p.stop), money(p.take_profit), zone)
    console.print()
    console.print(table)
    console.print(escape(review.summary))
    for p in review.positions:
        console.print(f"  [bold]{p.symbol}[/bold]: {escape(p.reason)}\n    [dim]Đổi quan điểm khi: {escape(p.change_if)}[/dim]")


def _print_history(history: dict, holdings: list) -> None:
    """Each listing held over the evenings recorded."""
    if not history:
        return
    from rich.table import Table

    from tradingagents.daily import history_rows

    table = Table(title="Lịch sử vị thế (theo nhật ký buổi tối)")
    for column in ("Mã", "Giữ từ", "Số buổi", "Giá khi đó", "Giá nay", "Thay đổi", "Thấp", "Cao", "Giá vốn", "Lãi/lỗ"):
        table.add_column(column)
    for row in history_rows(history, holdings):
        table.add_row(*[str(v) for v in row])
    console.print()
    console.print(table)


def _print_deep(suggested: list, runs: list) -> None:
    """The listings held that call for a full analysis, and the analyses run."""
    done = {r["symbol"] for r in runs}
    for c in suggested:
        if c["symbol"] not in done:
            console.print(f"[bold yellow]Nên phân tích sâu {c['symbol']}[/bold yellow] ({escape('; '.join(c['why']))}): "
                          f"`tradingagents --ticker {c['symbol']}.VN --portfolio tcbs`, hoặc chạy lại với --deep 1")
    for r in runs:
        when = f" [dim]({escape(r['source'])})[/dim]" if r.get("source") else ""
        console.print(f"\n[bold]Phân tích sâu {r['symbol']}: {escape(str(r['rating']))}[/bold]{when}\n"
                      f"{escape(r['decision'][:800])}")


def _write_daily_report(config, kind: str, basket: str, day: str, parts, open_page) -> None:
    """Write the routine's markdown and HTML report, say where, and offer the page."""
    from tradingagents import daily

    try:
        md, page = daily.write_report(config, kind, basket, day, parts)
    except Exception as exc:  # noqa: BLE001 — the terminal already shows the day
        console.print(f"[yellow]The report could not be written: {escape(str(exc))}[/yellow]")
        return
    if page:
        console.print(f"\n[green]HTML report:[/green] {page}")
    if md:
        console.print(f"[green]Markdown:[/green] {md}")
    if page and open_page is not False and (open_page or sys.stdin.isatty()):
        from cli.run import _open_page

        _open_page(page, ask=open_page is None)


@app.command()
def morning(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="The account: 'tcbs' or a JSON file")] = None,
    news: Annotated[bool, typer.Option("--news/--no-news", help="Read the overnight news of every listing held or "
                                                               "planned (one quick model call)")] = True,
    holdings: Annotated[bool, typer.Option("--holdings/--no-holdings", help="Review each listing held and set its "
                                                                         "strategy (one quick model call)")] = True,
    deep: Annotated[int, typer.Option("--deep", help="Analyse in full up to N listings held that call for it (most of "
                                                     "the capital, high-severity news, under the stop); each costs a "
                                                     "full run")] = 0,
    as_of: Annotated[str | None, typer.Option("--as-of", help="The day (YYYY-MM-DD); today by default")] = None,
    open_page: Annotated[bool | None, typer.Option("--open/--no-open", help="Open the HTML report in a browser "
                                                                            "without asking (default: ask at a terminal)")] = None,
):
    """Before the session: the plan's state, the orders for the day on the real account, and the
    overnight news that matters for the plan. Recorded in the journal so the evening can check
    which orders were carried out."""
    from tradingagents import daily
    from tradingagents.dataflows.config import get_config

    book = _book_or_none(portfolio)
    try:
        with console.status("Morning check..."):
            result = daily.morning(get_config(), basket, book, today=as_of, news=news, holdings=holdings, deep=deep)
    except Exception as exc:  # noqa: BLE001 — one line for a failed morning
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    from tradingagents import rank as ranking

    if ranking.session_open(result.day):
        console.print("[yellow]Đang trong phiên: giá là giá khớp hiện tại, không phải giá đóng cửa. Điều kiện các đợt chỉ tính "
                      "các phiên đã đóng cửa, và tài khoản ảo giữ lệnh đã đặt trước đó. Để theo dõi trong phiên, dùng "
                      "`tradingagents scan`.[/yellow]\n")
    if result.world:
        from tradingagents.global_markets import change_text

        console.print("[bold]Thế giới (phiên gần nhất)[/bold]: " + "; ".join(
            f"{r['name']} {r['close']:,.2f} ({'[green]' if r['change'] >= 0 else '[red]'}{change_text(r)}"
            f"{'[/green]' if r['change'] >= 0 else '[/red]'})" for r in result.world) + "\n")
    if result.commentary:
        console.print("[bold]Nhận định thị trường từ phiên trước[/bold]")
        for h in result.commentary:
            console.print(f"  - {escape(h)}")
        console.print()
    if result.research:
        console.print("[bold]Báo cáo phân tích mới[/bold]")
        for n in result.research:
            calls = ", ".join(f"{c['symbol']} {c['rating']}" + (f" {c['target_price']:,.0f}" if c.get("target_price") else "")
                              for c in n.get("calls") or [])
            console.print(f"  - {escape(n['broker'])} {n['report_date']}: {escape(n['title'])}"
                          + (f" ({escape(calls)})" if calls else ""))
        console.print()
    last = result.yesterday
    if last.get("rerank"):
        console.print(f"[bold yellow]Tối qua có tín hiệu nên xếp hạng lại:[/bold yellow] {escape('; '.join(last['rerank']))}\n")
    if result.watch is None:
        console.print(f"No ranking of {result.basket} has a buying plan; run `tradingagents rank {result.basket}`.")
    else:
        _print_watch(result.watch)
    if result.plan is not None:
        _print_orders(result.plan, result.guarded)
    if result.paper_orders:
        _print_paper_orders(result.paper_orders)
    if news:
        if result.alerts:
            console.print("\n[bold]Tin cần đọc trước phiên[/bold]")
            for a in result.alerts:
                mark = "[red]CAO[/red]" if a.severity == "high" else "[yellow]vừa[/yellow]"
                console.print(f"  {mark} {a.symbol}: {escape(a.headline)}\n      {escape(a.why)}")
        else:
            read = sum(len(v) for v in result.headlines.values())
            console.print(f"\nKhông có tin đáng chú ý ({read} tin của {len(result.headlines)} mã từ phiên trước).")
    if result.review is not None:
        _print_review(result.review, result.holdings)
    _print_history(result.history, result.holdings)
    _print_deep(result.deep_suggested, result.deep_runs)
    _write_daily_report(get_config(), "morning", result.basket, result.day, daily.morning_parts(result), open_page)


@app.command()
def evening(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    portfolio: Annotated[str | None, typer.Option("--portfolio", help="The account: 'tcbs' or a JSON file")] = None,
    holdings: Annotated[bool, typer.Option("--holdings/--no-holdings", help="Review each listing held on the day's "
                                                                         "closes (one quick model call)")] = True,
    deep: Annotated[int, typer.Option("--deep", help="Analyse in full up to N listings held that call for it")] = 0,
    as_of: Annotated[str | None, typer.Option("--as-of", help="The day (YYYY-MM-DD); today by default")] = None,
    open_page: Annotated[bool | None, typer.Option("--open/--no-open", help="Open the HTML report in a browser "
                                                                            "without asking (default: ask at a terminal)")] = None,
    reports: Annotated[bool, typer.Option("--reports/--no-reports", help="Try TCBS's list of reports (Cloudflare answers "
                                                                         "scripts with 403 for now); one quick model "
                                                                         "call per report read")] = False,
):
    """After the close (before TCBS's overnight processing): the basket screened on the day's
    closes, its breadth recorded, the plan checked, the account against it, the morning's orders
    checked, the return since the plan began, and whether to rank again."""
    from tradingagents import daily, research
    from tradingagents.dataflows.config import get_config

    book = _book_or_none(portfolio)
    try:
        with console.status(f"Evening {basket.upper()}: screening on today's closes...") as status:
            result = daily.evening(get_config(), basket, book, today=as_of, holdings=holdings, deep=deep,
                                   progress=lambda msg: status.update(f"Evening {basket.upper()}: {msg}"),
                                   executions=_tcbs_matches(portfolio, as_of),
                                   reports=research.scan_listing if reports else None)
    except Exception as exc:  # noqa: BLE001 — one line for a failed evening
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    from tradingagents import rank as ranking

    if not ranking.session_closed(result.day):
        console.print("[yellow]Phiên chưa đóng cửa: số liệu này là tạm thời và tài khoản ảo chưa được khớp. Chạy lại sau 15:00.[/yellow]\n")
    if result.reports is not None:
        console.print(("[yellow]" if result.reports.problem or result.reports.failed else "")
                      + escape(daily.reports_markdown(result.reports).replace("**", ""))
                      + ("[/yellow]" if result.reports.problem or result.reports.failed else "") + "\n")
    b = result.breadth
    share = lambda v: "n/a" if v is None else f"{v:.0%}"  # noqa: E731
    closes = ", ".join(f"{k} {v:,.2f}" for k, v in result.closes.items())
    console.print(f"[bold]{result.basket} ngày {result.day}[/bold]: {closes}. Độ rộng: trên MA50 {share(b['above_ma50'])}, "
                  f"trên MA200 {share(b['above_ma200'])}, tăng 20 phiên {share(b['up_20d'])}, "
                  f"khối ngoại {_pct_or_na(b['foreign_net'])} khối lượng\n")
    if result.watch is None:
        console.print(f"No ranking of {result.basket} has a buying plan; run `tradingagents rank {result.basket}`.")
        _write_daily_report(get_config(), "evening", result.basket, result.day, daily.evening_parts(result), open_page)
        return
    _print_watch(result.watch)
    if result.paper is not None:
        _print_paper(result.paper)
    if result.plan is not None:
        _print_orders(result.plan, result.guarded)
        console.print(f"Lệch kế hoạch: {daily.drift(result.plan):.1f} điểm % vốn.")
    if result.executions:
        console.print(f"Đã lưu {len(result.executions)} lệnh khớp thật hôm nay vào nhật ký "
                      "(xem bằng `tradingagents executions`).")
    if result.carried:
        done = [o for o in result.carried if o["done"] >= 0.99]
        console.print(f"Lệnh sáng nay: {len(done)}/{len(result.carried)} đã thực hiện"
                      + (": chưa xong " + ", ".join(f"{o['side']} {o['symbol']} ({o['done']:.0%})"
                                                   for o in result.carried if o["done"] < 0.99)
                         if len(done) < len(result.carried) else "."))
    if result.since:
        console.print(f"Từ {result.since}: tài khoản {_pct_or_na(result.account_return)}, VN30 {_pct_or_na(result.index_return)} "
                      "[dim](chưa tách tiền nạp/rút)[/dim]")
    if result.signals:
        console.print(f"\n[bold yellow]Nên xếp hạng lại[/bold yellow] (`tradingagents rank {result.basket} --portfolio tcbs`): "
                      + escape("; ".join(result.signals)))
    else:
        console.print("\n[green]Kế hoạch vẫn giữ nguyên; chưa cần xếp hạng lại.[/green]")
    if result.review is not None:
        _print_review(result.review, result.holdings)
    _print_history(result.history, result.holdings)
    _print_deep(result.deep_suggested, result.deep_runs)
    _write_daily_report(get_config(), "evening", result.basket, result.day, daily.evening_parts(result), open_page)


@app.command(name="research-ingest")
def research_ingest(
    inbox: Annotated[str | None, typer.Option("--inbox", help="Folder of reports to read; <research_dir>/inbox by "
                                                              "default")] = None,
    url: Annotated[list[str] | None, typer.Option("--url", help="A report's link, as the email gives it, quoted; "
                                                                "repeat it, or paste several separated by commas")] = None,
    reread: Annotated[bool, typer.Option("--reread", help="Read the archive again and replace those reports' notes; "
                                                          "one model call per report")] = False,
    only: Annotated[list[str] | None, typer.Option("--only", help="With --reread, only the files whose name holds "
                                                                  "this word, e.g. MWG; repeat it")] = None,
):
    """Read the brokers' research reports (PDF, markdown or text), from the inbox or by link, into
    notes the rankings read: each listing's rating and target price, the listings named without a
    rating, the market view, the thesis and the risks. One quick model call per report; each
    report read is moved to the archive, and one already read is not paid for twice."""
    from rich.table import Table

    from tradingagents import research
    from tradingagents.dataflows.config import get_config

    config = get_config()
    root = research.research_dir(config)
    if reread and (url or inbox):
        console.print("[red]--reread reads the archive: leave out --url and --inbox.[/red]")
        raise typer.Exit(code=1)
    try:
        failed = research.fetch_urls(config, url, inbox) if url else []
        results = failed + research.ingest(config, inbox=inbox, reread=reread, only=only)
    except Exception as exc:  # noqa: BLE001 — one line for a failed pass
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    if not results:
        console.print(f"No report in {inbox or root / 'inbox'}: drop the brokers' PDFs there, or pass --url.")
        return
    table = Table(title="Báo cáo đã đọc")
    for column in ("File", "Công ty CK", "Ngày", "Loại", "Khuyến nghị", "Vấn đề"):
        table.add_column(column)
    for name, note, problem in results:
        calls = "" if note is None else ", ".join(
            [*(f"{c.symbol} {c.rating}" + (f" {c.target_price:,.0f}" if c.target_price else "") for c in note.calls),
             *(f"{m.symbol} (nhắc đến)" for m in note.mentions)])
        table.add_row(escape(name), "" if note is None else escape(note.broker), "" if note is None else note.report_date,
                      "" if note is None else note.kind, escape(calls), f"[yellow]{escape(problem)}[/yellow]" if problem else "")
    console.print(table)
    console.print(f"Notes in {root / 'reports'}; the originals in {root / 'archive'}.")


@app.command()
def ui(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    port: Annotated[int, typer.Option("--port", help="The port on 127.0.0.1")] = 8700,
    open_page: Annotated[bool, typer.Option("--open/--no-open", help="Open the page in a browser")] = False,
):
    """The web UI on this machine: the overview, the real account's profit and loss, and the
    system's state, with a scan every 2 minutes in the session (no model). Read only: it places
    no order."""
    import socket
    import threading
    import webbrowser

    try:
        import uvicorn

        from tradingagents.ui.app import DIST, HOST, create_app
        from tradingagents.ui.replay import ReplayEngine
        from tradingagents.ui.runner import CommandRunner
        from tradingagents.ui.scanloop import ScanLoop
    except ImportError as exc:
        if exc.name not in {"fastapi", "uvicorn", "starlette"}:
            raise
        console.print('[red]Giao diện cần extra "ui": uv pip install --python .venv/bin/python -e ".[ui]"[/red]')
        raise typer.Exit(code=1) from None
    from tradingagents.dataflows.config import get_config

    if not (DIST / "index.html").is_file():
        console.print(f"[red]Chưa build giao diện ({DIST}): chạy `npm install && npm run build` trong thư mục ui/.[/red]")
        raise typer.Exit(code=1)
    with socket.socket() as probe:
        if probe.connect_ex((HOST, port)) == 0:
            console.print(f"[red]Cổng {port} đang được dùng: chọn cổng khác bằng --port.[/red]")
            raise typer.Exit(code=1)
    from tradingagents.ui.cf_access import ui_public_settings

    config = get_config()
    try:
        public_hosts, access = ui_public_settings(config)
    except ValueError as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    loop = ScanLoop(config, basket.upper())
    replay = ReplayEngine()
    runner = CommandRunner(portfolio="tcbs")
    loop.start()
    url = f"http://{HOST}:{port}"
    console.print(f"Giao diện TradingAgents: {url} (Ctrl+C để dừng). Trong phiên, quét mỗi 2 phút, không gọi model.")
    if open_page:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    try:
        # An open tab holds an endless stream: without a limit, Ctrl+C would wait for it forever.
        uvicorn.run(create_app(config, basket.upper(), loop, replay=replay, runner=runner,
                               public_hosts=public_hosts, access=access),
                    host=HOST, port=port, log_level="warning", timeout_graceful_shutdown=2)
    finally:
        loop.stop()


@app.command(name="screen-backtest")
def screen_backtest(
    basket: Annotated[str, typer.Argument(help="VN30")] = "VN30",
    start: Annotated[str, typer.Option("--start", help="First grid date, YYYY-MM-DD")] = "2025-01-01",
    end: Annotated[str | None, typer.Option("--end", help="Last grid date, YYYY-MM-DD (default: yesterday)")] = None,
    every: Annotated[int, typer.Option("--every", help="Days between grid dates")] = 20,
    top: Annotated[int, typer.Option("--top", help="How many picks per horizon and date")] = 5,
    csv: Annotated[str | None, typer.Option("--csv", help="Write every pick with its returns to this CSV")] = None,
):
    """Score the basket at each grid date as that day could have, and measure what the
    top and bottom picks returned over the next 20 and 60 sessions against the VN30 ETF
    and the basket's mean. No model runs; the basket is read once."""
    from rich.console import Console
    from rich.table import Table

    from tradingagents import screen_backtest as sb

    try:
        with console.status(f"Reading {basket.upper()}...") as status:
            result = sb.run(basket, start, end, every, top,
                            progress=lambda code: status.update(f"Reading {basket.upper()}: {code}"))
    except Exception as exc:  # noqa: BLE001 — one line for a failed pass
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    table = Table(title=f"{result.basket} screen backtest: {len(result.dates)} dates from {result.start} to {result.end} "
                        f"every {result.every} days, top and bottom {result.top} per horizon")
    for column in ("Horizon", "Group", "Hold", "Picks", "Mean return", "Mean alpha vs ETF", "Beat basket"):
        table.add_column(column, justify="right" if column not in ("Horizon", "Group") else "left")

    def pct(value):
        return "" if value != value else f"{value * 100:+.2f}%"

    for horizon in sb.HORIZONS:
        for group in ("top", "bottom"):
            for holding in sb.HOLDINGS:
                cell = result.cells.get((horizon, group, holding))
                if cell is None:
                    continue
                table.add_row(horizon, group, f"{holding}d", str(cell.count), pct(cell.mean_return), pct(cell.mean_alpha),
                              "" if cell.beat_basket_rate != cell.beat_basket_rate else f"{cell.beat_basket_rate * 100:.0f}%")
    Console(file=console.file, width=max(console.width, 110), force_terminal=console.is_terminal).print(table)
    console.print("Basket mean return over the dates: " + ", ".join(
        f"{h}d {pct(v)}" for h, v in result.basket_mean.items()))
    for note in result.notes:
        console.print(f"[yellow]{escape(note)}[/yellow]")
    console.print("A spread between top and bottom is what a useful horizon shows; a few dates prove little.")
    if csv:
        sb.picks_frame(result).to_csv(csv, index=False)
        console.print(f"Picks written to {csv}")


@app.command()
def portfolio(
    ticker: Annotated[str | None, typer.Option("--ticker", help="Say whether this ticker is held")] = None,
):
    """Show the TCBS account's stock holdings and cash (needs `login tcbs`); pass `--portfolio tcbs`
    to a run to have the trader and risk agents size against it."""
    from datetime import datetime

    from rich.console import Console
    from rich.table import Table

    from tradingagents.dataflows.errors import VendorError
    from tradingagents.dataflows.vendors import tcbs

    try:
        data = tcbs.book()
    except VendorError as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None

    def vnd(value):
        return "" if value is None else f"{value:,.0f}"

    total_value = total_cost = 0.0
    for account in data["accounts"]:
        title = f"{account['accountType']} {account['accountNo']}"
        if account["error"]:
            console.print(f"[yellow]{escape(title)}: {escape(account['error'])}[/yellow]")
            continue
        table = Table(title=f"TCBS {title} ({escape(account['accountName'] or '')})")
        for column, justify in (("Symbol", "left"), ("Quantity", "right"), ("Avg price", "right"),
                                ("Cost", "right"), ("Market value", "right"), ("P/L", "right"), ("P/L %", "right"),
                                ("Note", "left")):
            table.add_column(column, justify=justify)
        for h in account["holdings"]:
            notes = []
            if not h["stock"]:
                notes.append(f"security type {h['secType']}, not a stock")
            if h["settling"]:
                notes.append(f"{h['settling']:,.0f} settling")
            if h["mortgaged"]:
                notes.append(f"{h['mortgaged']:,.0f} pledged")
            cost = h["avgPrice"] * h["quantity"] if h["avgPrice"] is not None else None
            value = h["marketValue"]
            pl = value - cost if cost is not None and value is not None else None
            colour = "green" if pl and pl > 0 else "red" if pl and pl < 0 else "white"
            pct = f"[{colour}]{pl / cost * 100:+.1f}%[/{colour}]" if pl is not None and cost else ""
            table.add_row(h["symbol"], vnd(h["quantity"]), vnd(h["avgPrice"]), vnd(cost), vnd(value),
                          f"[{colour}]{vnd(pl)}[/{colour}]", pct, "; ".join(notes))
            if h["stock"]:
                total_value += value or 0.0
                total_cost += cost or 0.0
        # The columns need about 120 cells; a narrower terminal scrolls sideways rather than truncating.
        Console(file=console.file, width=max(console.width, 125), force_terminal=console.is_terminal).print(table)
        console.print(f"Cash: {vnd(account['cash'])} VND\n")
    if total_cost:
        pl_all = total_value - total_cost
        console.print(f"All stock: cost {vnd(total_cost)} VND, market value {vnd(total_value)} VND, "
                      f"P/L {pl_all:+,.0f} VND ({pl_all / total_cost * 100:+.1f}%)")
    derivatives = data.get("derivatives")
    if isinstance(derivatives, dict) and derivatives.get("error"):
        console.print(f"[yellow]Derivatives account: {escape(derivatives['error'])}[/yellow]")
    elif derivatives:
        console.print(f"Derivatives account {derivatives['accountNo']}: cash {vnd(derivatives['cash'])} VND, "
                      f"available {vnd(derivatives['available'])}, initial margin {vnd(derivatives['initial_margin'])}, "
                      f"variation margin {vnd(derivatives['variation_margin'])}, margin required "
                      f"{vnd(derivatives['margin_required'])}")
        for p in derivatives["positions"]:
            side = "long" if p["net"] > 0 else "short"
            console.print(f"  {p['symbol']}: {side} {abs(p['net']):,.0f} contract(s) at {p['avgPrice']:,.1f}, "
                          f"last {p['lastPrice']:,.1f}, unrealized {vnd(p['unrealized'])} VND, expiry {p['expiry']}")
        if not derivatives["positions"]:
            console.print("  no open futures position")
    if ticker:
        held = tcbs.portfolio().position_in(ticker)
        console.print(f"{ticker.upper()}: " + (f"held, {held.quantity:,.0f} shares at {vnd(held.average_price)} VND average"
                                              if held else "not held"))
    expires = data.get("token_expires_at")
    if isinstance(expires, (int, float)):
        console.print(f"[dim]TCBS sign-in valid until {datetime.fromtimestamp(expires):%Y-%m-%d %H:%M}[/dim]")


@app.command()
def tickers(
    basket: Annotated[str, typer.Argument(help="HOSE, VN30, HNX, HNX30, UPCOM, VN100, MIDCAP, ...")] = "VN30",
    plain: Annotated[bool, typer.Option("--plain", help="One symbol per line, for scripts")] = False,
):
    """List the Vietnamese tickers in a TCBS basket with today's quote (needs `login tcbs`)."""
    from rich.table import Table

    from tradingagents.dataflows.errors import VendorError
    from tradingagents.dataflows.vendors import tcbs

    try:
        rows = tcbs.list_symbols(basket)
    except (VendorError, ValueError) as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    if plain:
        for row in rows:
            print(f"{row['symbol']}.VN")
        return
    table = Table(title=f"TCBS {basket.upper()}: {len(rows)} tickers (prices in VND)")
    for column, justify in (("Ticker", "left"), ("Last", "right"), ("Change %", "right"),
                            ("Volume", "right"), ("Ceiling", "right"), ("Floor", "right")):
        table.add_column(column, justify=justify)

    def num(value, digits=0):
        return "" if value is None else f"{value:,.{digits}f}"

    for row in rows:
        pct = row["change_percent"]
        colour = "green" if pct and pct > 0 else "red" if pct and pct < 0 else "yellow"
        table.add_row(f"{row['symbol']}.VN", num(row["price"]), f"[{colour}]{num(pct, 2)}[/{colour}]",
                      num(row["volume"]), num(row["ceiling"]), num(row["floor"]))
    console.print(table)
    console.print("Use the ticker with its .VN suffix, e.g. `tradingagents --ticker FPT.VN --date YYYY-MM-DD`.")


@app.command(name="docgraph-sync")
def docgraph_sync(
    url: Annotated[str | None, typer.Option("--url", help="DocGraph server; default TRADINGAGENTS_DOCGRAPH_URL")] = None,
    replace: Annotated[bool, typer.Option("--replace", help="Re-index runs already in DocGraph")] = False,
):
    """Index every saved analysis under results_dir into DocGraph, for later runs to recall."""
    from tradingagents.memory.docgraph import DocgraphMemory

    config = {**DEFAULT_CONFIG, "docgraph_url": url or DEFAULT_CONFIG.get("docgraph_url")}
    memory = DocgraphMemory(config)
    if not memory.enabled:
        console.print("[red]Set --url or TRADINGAGENTS_DOCGRAPH_URL (e.g. http://127.0.0.1:8088).[/red]")
        raise typer.Exit(code=1)
    try:
        published, skipped = memory.sync_logs(config["results_dir"], replace=replace)
    except Exception as exc:
        console.print(f"[red]DocGraph at {escape(memory.url)} failed: {escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    console.print(f"Indexed {published} analyses into DocGraph folder '{memory.folder}', skipped {skipped}.")


# The plans `login` and `logout` take: the providers signed in to, not keyed,
# and the data vendors that sign in with a token (TCBS).
Plan = StrEnum("Plan", {name: name for name in (*SIGNED_IN_PROVIDERS, "tcbs")})


def _login_tcbs() -> None:
    """Exchange a TCInvest API key and a Smart OTP for the JWT the TCBS vendor sends."""
    from tradingagents.dataflows.errors import VendorError
    from tradingagents.dataflows.vendors import tcbs

    console.print("Sign in to TCBS iFlash Open API. The API key is generated on TCInvest; "
                  "the OTP is the Smart OTP (iOTP) from the TCInvest app.")
    api_key = os.environ.get("TCBS_API_KEY") or ""
    if api_key:
        console.print("Using the API key from TCBS_API_KEY.")
    else:
        api_key = typer.prompt("TCBS API key", hide_input=True)
    otp = typer.prompt("Smart OTP")
    try:
        record = tcbs.sign_in(api_key, otp)
    except VendorError as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    expires = record.get("api_key_expires")
    console.print("[green]Signed in to TCBS.[/green]"
                  + (f" The API key expires {escape(expires)}." if expires else ""))
    console.print(f"Token kept in {tcbs.AUTH_FILE}; run `tradingagents login tcbs` again when TCBS refuses it.")


def _login_claude() -> None:
    """Sign in to Anthropic through the Anthropic CLI (`ant auth login`)."""
    from tradingagents.llm_clients import claude_auth

    try:
        who = claude_auth.sign_in(say=lambda line: console.print(line, markup=False, highlight=False))
    except claude_auth.ClaudeAuthError as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    console.print(f"[green]Signed in to Anthropic ({escape(who)}).[/green]")
    console.print("Runs on this sign-in bill the organization it belongs to at API rates.")


@app.command()
def login(plan: Annotated[Plan, typer.Argument(help="The plan, sign-in or data vendor to sign in to")]):
    """Sign in with your ChatGPT Plus or Pro plan (chatgpt), your Anthropic account (claude),
    or to the TCBS data API (tcbs)."""
    if plan == "tcbs":
        _login_tcbs()
        return
    if plan == "claude":
        _login_claude()
        return
    from tradingagents.llm_clients import chatgpt_auth

    try:
        # One unwrapped line, so the sign-in address can be copied whole.
        email = chatgpt_auth.sign_in(
            say=lambda line: console.print(line, soft_wrap=True, markup=False, highlight=False))
    except chatgpt_auth.ChatGPTAuthError as exc:
        console.print(f"[red]{escape(str(exc))}[/red]")
        raise typer.Exit(code=1) from None
    console.print(f"[green]Signed in to ChatGPT as {escape(email)}.[/green]")


@app.command()
def logout(plan: Annotated[Plan, typer.Argument(help="The plan or data vendor to sign out of")]):
    """Sign out of your ChatGPT plan (revoke this machine's access and forget it), or forget the TCBS token."""
    if plan == "tcbs":
        from tradingagents.dataflows.vendors import tcbs

        console.print("Signed out of TCBS." if tcbs.sign_out() else "Not signed in to TCBS.")
        return
    if plan == "claude":
        from tradingagents.llm_clients import claude_auth

        outcome = claude_auth.sign_out()
        if outcome == "revoked":
            console.print("Signed out of Anthropic.")
        elif outcome == "kept":
            console.print(f"[yellow]The `ant` command is not available to sign out; "
                          f"{escape(claude_auth.INSTALL_HINT)}[/yellow]")
        else:
            console.print("Not signed in to Anthropic.")
        return
    from tradingagents.llm_clients import chatgpt_auth

    outcome = chatgpt_auth.sign_out()
    if outcome == "revoked":
        console.print("Signed out of ChatGPT.")
    elif outcome == "forgotten":
        console.print("[yellow]Signed out here, but OpenAI could not be reached to revoke the sign-in; "
                      "it stays valid at OpenAI until it expires.[/yellow]")
    else:
        console.print("Not signed in to ChatGPT.")


if __name__ == "__main__":
    app()
