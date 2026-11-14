"""Replay / backtest engine: walks market.db sessions through the paper account."""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

VND_FACTOR = 1.0  # collect stores prices in VND (TCBS API, not vnstock's thousand-VND)


# ---------------------------------------------------------------------------
# Data helpers — read market.db
# ---------------------------------------------------------------------------


def _load_sessions(db_path: str | Path) -> list[str]:
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT DISTINCT day FROM bars_1m ORDER BY day").fetchall()
        return [r[0] for r in rows]
    finally:
        con.close()


def _db_minutes(con: sqlite3.Connection, symbol: str, day: str) -> list[dict] | None:
    rows = con.execute(
        "SELECT ts, open, high, low, close, volume FROM bars_1m "
        "WHERE symbol = ? AND day = ? ORDER BY ts",
        (symbol, day),
    ).fetchall()
    if not rows:
        return None
    return [
        {
            "time": ts.split(" ", 1)[1][:5] if " " in ts else ts[:5],
            "open": o * VND_FACTOR,
            "high": h * VND_FACTOR,
            "low": lo * VND_FACTOR,
            "close": c * VND_FACTOR,
            "volume": vol,
        }
        for ts, o, h, lo, c, vol in rows
    ]


def _db_bar(con: sqlite3.Connection, symbol: str, day: str) -> dict | None:
    row = con.execute(
        "SELECT "
        "  (SELECT open FROM bars_1m WHERE symbol = ?1 AND day = ?2 ORDER BY ts LIMIT 1),"
        "  MAX(high), MIN(low),"
        "  (SELECT close FROM bars_1m WHERE symbol = ?1 AND day = ?2 ORDER BY ts DESC LIMIT 1),"
        "  SUM(volume) "
        "FROM bars_1m WHERE symbol = ?1 AND day = ?2",
        (symbol, day),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return {
        "Open": row[0] * VND_FACTOR,
        "High": row[1] * VND_FACTOR,
        "Low": row[2] * VND_FACTOR,
        "Close": row[3] * VND_FACTOR,
    }


def _close_prices(con: sqlite3.Connection, day: str) -> dict[str, float]:
    rows = con.execute(
        "SELECT symbol, close FROM bars_1m AS a "
        "WHERE day = ? AND ts = (SELECT MAX(ts) FROM bars_1m WHERE symbol = a.symbol AND day = a.day)",
        (day,),
    ).fetchall()
    return {s: c * VND_FACTOR for s, c in rows}


# ---------------------------------------------------------------------------
# ReplayEngine
# ---------------------------------------------------------------------------

_DELAY = {0: 0, 1: 2.0, 10: 0.2, 50: 0.04, 100: 0.02}


class ReplayEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # not paused
        self._stop_flag = threading.Event()
        self._thread: threading.Thread | None = None
        self._state: dict[str, Any] = _idle_state()
        self._version = 0

    @property
    def version(self) -> int:
        return self._version

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self, config: dict, basket: str, capital: float = 10_000_000,
              speed: int = 1) -> None:
        self._stop_thread()
        with self._lock:
            self._state = _idle_state()
            self._version += 1
        self._stop_flag.clear()
        self._pause_event.set()
        with self._lock:
            self._state = {**_idle_state(), "status": "starting",
                           "_config": config, "_basket": basket, "_capital": capital}
            self._version += 1
        self._thread = threading.Thread(
            target=self._run, args=(config, basket, capital, speed), daemon=True,
        )
        self._thread.start()

    def pause(self) -> None:
        self._pause_event.clear()
        with self._lock:
            if self._state["status"] in ("running", "starting"):
                self._state["status"] = "paused"
                self._version += 1

    def resume(self) -> None:
        self._pause_event.set()
        with self._lock:
            if self._state["status"] == "paused":
                self._state["status"] = "running"
                self._version += 1

    def set_speed(self, speed: int) -> None:
        with self._lock:
            self._state["speed"] = speed
            self._version += 1

    def seek(self, day_index: int) -> None:
        self._stop_thread()
        with self._lock:
            config = self._state.get("_config")
            basket = self._state.get("_basket")
            capital = self._state.get("_capital", 10_000_000)
        if config is None:
            return
        self._stop_flag.clear()
        self._pause_event.set()
        self._thread = threading.Thread(
            target=self._run, args=(config, basket, capital, 0, day_index), daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_thread()
        with self._lock:
            self._state = _idle_state()
            self._version += 1

    # -- internals --

    def _stop_thread(self) -> None:
        self._stop_flag.set()
        self._pause_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _run(self, config: dict, basket: str, capital: float, speed: int,
             seek_to: int | None = None) -> None:
        from tradingagents import paper, rank

        db_path = _resolve_db(config)
        if not Path(db_path).is_file():
            with self._lock:
                self._state = {**_idle_state(), "status": "done",
                               "error": "market.db not found"}
                self._version += 1
            return

        days = _load_sessions(db_path)
        if not days:
            with self._lock:
                self._state = {**_idle_state(), "status": "done",
                               "error": "no sessions in market.db"}
                self._version += 1
            return

        # Cache index bars once (empty in tests)
        index_bars_cache: dict = {}

        def cached_index_bars(code: str, as_of: str):
            key = (code, as_of)
            if key not in index_bars_cache:
                index_bars_cache[key] = rank._index_bars(code, as_of)
            return index_bars_cache[key]

        # VN30 benchmark closes
        try:
            vn30_bars = cached_index_bars("VN30", days[-1])
            vn30_closes = {}
            if vn30_bars is not None and not vn30_bars.empty:
                for _, row in vn30_bars.iterrows():
                    d = str(row["Date"])[:10]
                    vn30_closes[d] = float(row["Close"])
        except Exception:
            vn30_closes = {}

        # Fresh paper account in a temp dir — rank.watch reads the real results_dir
        tmp_results = Path(config["results_dir"]) / "_replay"
        tmp_results.mkdir(parents=True, exist_ok=True)
        paper_config = {**config, "results_dir": str(tmp_results)}
        paper.start(paper_config, basket, capital, replace=True)

        con = sqlite3.connect(db_path)
        equity_curve: list[dict] = []
        all_trades: list[dict] = []
        last_decisions: list[dict] = []
        vn30_start = vn30_closes.get(days[0])
        prev_closes: dict[str, float] = {}

        target_day = seek_to if seek_to is not None else len(days) - 1

        with self._lock:
            self._state = {
                "status": "running", "speed": speed, "day_index": 0,
                "days": days, "current_day": days[0],
                "equity_curve": [], "positions": [], "trades": [],
                "alerts": [], "decisions": [],
                "stats": _empty_stats(capital),
                "_config": config, "_basket": basket, "_capital": capital,
            }
            self._version += 1

        try:
            for i, day in enumerate(days):
                if self._stop_flag.is_set():
                    break
                if i > target_day:
                    break

                # Pause support
                self._pause_event.wait()
                if self._stop_flag.is_set():
                    break

                # Fake hanoi_now to evening of this day so paper.place sees it as pre-session
                fake_now = datetime.fromisoformat(f"{day}T08:30:00")
                _patch = rank.hanoi_now
                rank.hanoi_now = lambda _fn=fake_now: _fn

                try:
                    w = rank.watch(config, basket, day, index_bars=cached_index_bars)
                    # Use prev day's close, or this day's close on day 0
                    day_closes = prev_closes or _close_prices(con, day)

                    def _price_fn(s, _p=day_closes):
                        return _p.get(s)

                    paper.place(paper_config, basket, w, day, price=_price_fn)

                    # Fill with market.db data
                    vn30_close = vn30_closes.get(day)
                    evening = paper.fill(
                        paper_config, basket, day,
                        bar=lambda s, d, _c=con: _db_bar(_c, s, d),
                        minutes=lambda s, d, _c=con: _db_minutes(_c, s, d),
                        vn30_close=vn30_close,
                    )
                finally:
                    rank.hanoi_now = _patch

                # Collect results
                state = paper.load(paper_config, basket)
                prev_closes = _close_prices(con, day)

                vn30_bench = (capital * vn30_close / vn30_start
                              if vn30_start and vn30_close else capital)
                equity = state["cash"] + sum(
                    lot["shares"] * lot["price"] for lot in state.get("lots", [])
                ) if state else capital
                # Use paper's equity mark if available
                if state and state.get("equity"):
                    last_mark = state["equity"][-1]
                    equity = last_mark["value"]

                equity_curve.append({
                    "day": day, "equity": round(equity),
                    "cash": round(state["cash"]) if state else round(capital),
                    "vn30_benchmark": round(vn30_bench),
                })

                if evening and evening.trades:
                    for t in evening.trades:
                        all_trades.append(t)

                # Decisions from paper state
                last_decisions = []
                if state and state.get("decisions", {}).get(day):
                    last_decisions = state["decisions"][day]

                # Positions
                positions = []
                if state:
                    shares_map: dict[str, float] = {}
                    cost_map: dict[str, float] = {}
                    for lot in state.get("lots", []):
                        s = lot["symbol"]
                        shares_map[s] = shares_map.get(s, 0) + lot["shares"]
                        cost_map.setdefault(s, [])
                        cost_map[s].append(lot)
                    for s, q in sorted(shares_map.items()):
                        if q <= 0:
                            continue
                        lots = cost_map[s]
                        avg = sum(lt["shares"] * lt["price"] for lt in lots) / sum(lt["shares"] for lt in lots)
                        px = prev_closes.get(s, avg)
                        positions.append({"symbol": s, "shares": int(q), "cost": round(avg, 2), "price": round(px, 2)})

                # Stats
                ret_pct = (equity / capital - 1) * 100
                vn30_pct = (vn30_bench / capital - 1) * 100 if vn30_start else 0
                peak = max((e["equity"] for e in equity_curve), default=capital)
                dd = (peak - equity) / peak * 100 if peak else 0
                max_dd = max(dd, self._state.get("stats", {}).get("max_drawdown", 0))

                with self._lock:
                    self._state.update({
                        "status": "running", "day_index": i,
                        "current_day": day, "speed": speed,
                        "equity_curve": list(equity_curve),
                        "positions": positions,
                        "trades": [_trade_dict(t) for t in all_trades],
                        "decisions": last_decisions,
                        "alerts": [],
                        "stats": {
                            "capital": round(capital), "equity": round(equity),
                            "return_pct": round(ret_pct, 2),
                            "vn30_pct": round(vn30_pct, 2),
                            "alpha": round(ret_pct - vn30_pct, 2),
                            "max_drawdown": round(max_dd, 2),
                        },
                    })
                    self._version += 1

                # Delay between sessions
                delay = _DELAY.get(speed, 0)
                if delay > 0 and i < target_day:
                    deadline = time.monotonic() + delay
                    while time.monotonic() < deadline:
                        if self._stop_flag.is_set():
                            break
                        self._pause_event.wait(timeout=0.05)
                        if self._stop_flag.is_set():
                            break

        except Exception as exc:
            logger.exception("Replay failed at session %s", day)
            with self._lock:
                self._state["error"] = str(exc)
        finally:
            con.close()
            with self._lock:
                if self._state["status"] == "running":
                    self._state["status"] = "done"
                self._version += 1


def _trade_dict(t: dict) -> dict:
    return {
        "day": t.get("day", ""),
        "symbol": t.get("symbol", ""),
        "side": t.get("side", ""),
        "shares": t.get("shares", 0),
        "price": t.get("price", 0),
        "time": t.get("time"),
    }


def _idle_state() -> dict:
    return {
        "status": "idle", "speed": 1, "day_index": 0,
        "days": [], "current_day": "",
        "equity_curve": [], "positions": [], "trades": [],
        "alerts": [], "decisions": [],
        "stats": _empty_stats(0),
    }


def _empty_stats(capital: float) -> dict:
    return {
        "capital": round(capital), "equity": round(capital),
        "return_pct": 0, "vn30_pct": 0, "alpha": 0, "max_drawdown": 0,
    }


def _resolve_db(config: dict) -> str:
    given = config.get("market_db_path")
    if given:
        return str(Path(given).expanduser())
    return str(Path(config["results_dir"]).expanduser() / "market.db")
