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
    from rich.table import Table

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
    s = result.stance
    console.print(f"[bold]Kế hoạch từ xếp hạng {result.basket} ngày {result.ranked_on}[/bold] ({s.stance}): "
                  f"{s.exposure_pct:g}% cổ phiếu ngay, tối đa {s.target_pct:g}%")
    table = Table()
    for column in ("Đợt", "Thay đổi", "Điều kiện", "Kiểm tra theo", "Trạng thái"):
        table.add_column(column)
    for t in result.triggers:
        if t.rule is None:
            status = "[yellow]tự kiểm tra[/yellow]"
        elif t.hit:
            status = f"[green]đạt ngày {t.hit}[/green]"
        elif t.last_close is None:
            status = "[yellow]không đọc được chỉ số[/yellow]"
        else:
            status = f"chưa đạt ({t.rule.index} {t.last_close:,.2f}, cách {t.distance:+.1%})"
        table.add_row("Giảm" if t.label == "cut" else t.label, t.change, escape(t.trigger),
                      t.rule.describe() if t.rule else "-", status)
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
    if portfolio:
        try:
            book = _load_book(portfolio)
        except Exception as exc:  # noqa: BLE001 — the plan above still stands
            console.print(f"\n[yellow]The account could not be read, so no orders are listed: {escape(str(exc))}[/yellow]")
            raise typer.Exit(code=1) from None
        _print_orders(ranking.rebalance(result, book))


_SIDE_VI = {"buy": "[green]MUA[/green]", "sell": "[red]BÁN[/red]", "": "giữ nguyên"}
_NOTE_VI = (("not in the plan: sell", "không có trong kế hoạch: bán"), ("tranche", "đợt"), ("(waiting)", "(chờ)"),
            ("(met)", "(đã đạt)"), ("now", "ngay"), ("in the entry zone", "trong vùng mua"),
            ("above the entry zone", "trên vùng mua, chờ giá về"), ("below the entry zone", "dưới vùng mua"),
            ("under its stop", "đã dưới mức cắt lỗ"), ("no price", "không lấy được giá"),
            ("held; its tranche has not triggered, so it is left as it is", "đang giữ; đợt chưa đạt nên để nguyên"),
            ("hold: under its share, but the plan buys no more", "thấp hơn mục tiêu nhưng kế hoạch không mua thêm"),
            ("buy,", "mua mới,"), ("add,", "mua thêm,"), ("hold,", "giữ,"), ("trim,", "bán bớt,"))


def _vi(text: str) -> str:
    for en, vi in _NOTE_VI:
        text = text.replace(en, vi)
    return text


def _print_orders(plan) -> None:
    """The account against the plan, and the orders that close the gap."""
    from rich.table import Table

    table = Table(title="Tài khoản thật so với kế hoạch")
    for column in ("Mã", "Kế hoạch", "Đang có", "% vốn thật", "% mục tiêu", "Lệnh", "Số lượng", "Giá", "Ghi chú"):
        table.add_column(column)
    for o in plan.orders:
        lots = [f"{o.shares:,}"] if o.shares else []
        qty = " + ".join(lots + ([f"{o.odd} lẻ"] if o.odd else [])) if o.side else "-"
        table.add_row(o.symbol, _vi(o.plan), f"{o.held:,.0f}", f"{o.held_pct:.1f}%", f"{o.target_pct:.1f}%",
                      _SIDE_VI[o.side], qty, "-" if o.price is None else f"{o.price:,.0f}",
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
