"""The risk guard: hard limits every order passes before it is placed, paper or real.

No model decides here. Each order the plan proposes is checked against the account
and the limits below, in a fixed order, and comes back accepted, reduced (to the size
the limits allow) or blocked, with its reasons:

- **kill switch**: a file ``<results_dir>/KILL`` (or ``risk_kill_switch`` in the config)
  blocks every order until it is removed.
- **duplicates**: an order on a listing that already has one pending the same side today.
- **prices**: an order without a fresh price, or whose price is outside the day's band
  (±7% of the reference on HOSE) or far from the last match.
- **losses**: below the daily or weekly loss limit, buying stops (selling still goes).
- **T+2**: a sale only of shares that have settled.
- **cash**: no margin: buys are cut to the cash there is after the sales.
- **size**: one listing, one sector and one order each kept under their share of capital.
- **count**: at most so many orders a day.

Sales are checked first, so their proceeds pay for the buys.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

LOT = 100


@dataclass
class Limits:
    max_position_pct: float = 30.0        # one listing's share of capital after the order
    max_sector_pct: float = 45.0          # one sector's share of capital after the order
    max_order_pct: float = 20.0           # one order's value as a share of capital
    max_orders_per_day: int = 12
    daily_loss_pct: float = 3.0           # a fall in equity since the last evening that stops buying
    weekly_loss_pct: float = 7.0          # the same over five evenings
    band_pct: float = 7.0                 # HOSE's daily price band around the reference
    max_deviation_pct: float = 3.0        # an order's price from the last match
    allow_margin: bool = False
    fee_pct: float = 0.15                 # per side, kept aside when buying
    min_order_value: float = 0.0          # an order smaller than this (VND) is not worth its fees

    @classmethod
    def from_config(cls, config: dict) -> Limits:
        given = config.get("risk_limits") or {}
        return cls(**{k: v for k, v in given.items() if k in cls.__dataclass_fields__})


@dataclass
class Position:
    shares: float
    price: float | None
    sellable: float | None = None          # settled shares; None when unknown (all count)
    reference: float | None = None         # the last session's close, for the band


@dataclass
class Account:
    cash: float
    positions: dict[str, Position]
    equity_last_evening: float | None = None
    equity_week_ago: float | None = None
    orders_today: int = 0
    pending: set[tuple[str, str]] = field(default_factory=set)   # (symbol, side) already placed today

    @property
    def equity(self) -> float:
        return self.cash + sum(p.shares * (p.price or 0) for p in self.positions.values())


@dataclass
class Proposal:
    symbol: str
    side: str                              # "buy" or "sell"
    shares: int
    price: float | None                    # the order's price (a limit), VND
    reference: float | None = None         # the last close, when the position does not carry it


@dataclass
class Decision:
    proposal: Proposal
    status: str                            # "accepted", "reduced" or "blocked"
    shares: int                            # what may be placed
    reasons: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status != "blocked" and self.shares > 0


def killed(config: dict) -> bool:
    return bool(config.get("risk_kill_switch")) or (Path(config["results_dir"]).expanduser() / "KILL").exists()


def _lots(shares: float) -> int:
    """Whole shares; round lots stay whole, the rest is an odd lot."""
    return max(0, int(shares))


def _blocked(p: Proposal, why: list[str], reason: str) -> Decision:
    return Decision(p, "blocked", 0, why + [reason])


def check(proposals: list[Proposal], account: Account, limits: Limits, config: dict,
          sector=None) -> list[Decision]:
    """Each proposal decided against the account and the limits, sales first; the account is not
    changed, but each accepted order counts against the next (its cash, its sector, the day's count)."""
    if sector is None:
        from tradingagents.rank import sector
    equity = account.equity
    cash = account.cash
    count = account.orders_today
    holdings = {s: p.shares * (p.price or 0) for s, p in account.positions.items()}
    kill = killed(config)
    losing_day = (account.equity_last_evening and equity < account.equity_last_evening * (1 - limits.daily_loss_pct / 100))
    losing_week = (account.equity_week_ago and equity < account.equity_week_ago * (1 - limits.weekly_loss_pct / 100))
    out = []
    for p in sorted(proposals, key=lambda p: p.side != "sell"):
        why: list[str] = []
        shares = _lots(p.shares)

        held = account.positions.get(p.symbol)
        if kill:
            out.append(_blocked(p, why, "kill switch on"))
            continue
        if (p.symbol, p.side) in account.pending:
            out.append(_blocked(p, why, "already an order on this listing today"))
            continue
        if not p.price or p.price <= 0:
            out.append(_blocked(p, why, "no price"))
            continue
        last = held.price if held and held.price else None
        reference = (held.reference if held and held.reference else None) or p.reference
        if reference and abs(p.price / reference - 1) * 100 > limits.band_pct:
            out.append(_blocked(p, why, f"price {p.price:,.0f} outside the ±{limits.band_pct:g}% band of {reference:,.0f}"))
            continue
        if last and abs(p.price / last - 1) * 100 > limits.max_deviation_pct:
            out.append(_blocked(p, why, f"price {p.price:,.0f} more than {limits.max_deviation_pct:g}% from the last {last:,.0f}"))
            continue
        if count >= limits.max_orders_per_day:
            out.append(_blocked(p, why, f"the day's {limits.max_orders_per_day} orders are used"))
            continue
        if p.side == "sell":
            available = held.shares if held else 0
            if held and held.sellable is not None:
                available = min(available, held.sellable)
            if available <= 0:
                out.append(_blocked(p, why, "no settled shares to sell (T+2)"))
                continue
            if shares > available:
                why.append(f"cut to the {available:,.0f} settled shares (T+2)")
                shares = _lots(available)
            value = shares * p.price
            cash += value * (1 - limits.fee_pct / 100 - 0.1 / 100)          # the 0.1% sales tax
            holdings[p.symbol] = holdings.get(p.symbol, 0) - value
        else:
            if losing_week:
                out.append(_blocked(p, why, f"equity down over {limits.weekly_loss_pct:g}% in five evenings: no buying"))
                continue
            if losing_day:
                out.append(_blocked(p, why, f"equity down over {limits.daily_loss_pct:g}% since the last evening: no buying"))
                continue
            caps = []
            if not limits.allow_margin:
                caps.append((max(0.0, cash) / (p.price * (1 + limits.fee_pct / 100)), "the cash there is (no margin)"))
            caps.append(((equity * limits.max_order_pct / 100) / p.price, f"{limits.max_order_pct:g}% of capital an order"))
            room = equity * limits.max_position_pct / 100 - holdings.get(p.symbol, 0)
            caps.append((room / p.price, f"{limits.max_position_pct:g}% of capital in one listing"))
            in_sector = sum(v for s, v in holdings.items() if sector(s) == sector(p.symbol))
            caps.append(((equity * limits.max_sector_pct / 100 - in_sector) / p.price,
                         f"{limits.max_sector_pct:g}% of capital in {sector(p.symbol)}"))
            for allowed, rule in caps:
                if shares > allowed:
                    shares = _lots(allowed)
                    why.append(f"cut to {shares:,} shares by {rule}")
            if shares <= 0:
                out.append(_blocked(p, why, "nothing left to buy within " + why[-1].split(" by ", 1)[-1] if why else "nothing to buy"))
                continue
            if shares * p.price < limits.min_order_value:
                out.append(_blocked(p, why, f"under the {limits.min_order_value:,.0f} VND worth an order"))
                continue
            value = shares * p.price
            cash -= value * (1 + limits.fee_pct / 100)
            holdings[p.symbol] = holdings.get(p.symbol, 0) + value
        count += 1
        out.append(Decision(p, "reduced" if shares < _lots(p.shares) else "accepted", shares, why))
    return out


def proposals_from(plan) -> list[Proposal]:
    """The rebalance's orders as proposals, at their last prices."""
    return [Proposal(o.symbol, o.side, o.shares + o.odd, o.price) for o in plan.orders if o.side]
