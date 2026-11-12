"""Profit and loss of the real account, for the UI: computed by code from TCBS's numbers, never
by a model. Prices are in VND; a number that is missing leaves its result None, never a guess."""

from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass
class Holding:
    symbol: str
    shares: float
    cost: float | None                       # average cost price
    price: float | None                      # the last scan's match in the session, else the close
    ref: float | None = None                 # the reference: the last close before today
    available: float | None = None           # the part that can be sold now
    settling: float | None = None            # the part still arriving (T+2)
    stop: float | None = None                # from the latest holdings review
    zone: tuple[float, float] | None = None  # the plan's entry zone


def holdings_from_book(data: dict) -> list[dict]:
    """The stock holdings of ``tcbs.book()`` summed across its sub-accounts, by symbol: shares,
    available, settling, cost (weighted by quantity) and TCBS's price. Only a whole book reaches here:
    the UI's scan keeps a book only when ``tcbs.portfolio_from_book`` accepts it."""
    totals: dict[str, dict] = {}
    for account in data.get("accounts") or []:
        for h in account.get("holdings") or []:
            if not h.get("stock"):
                continue
            slot = totals.setdefault(h["symbol"], {"symbol": h["symbol"], "shares": 0.0, "available": 0.0,
                                                   "settling": 0.0, "price": h.get("currentPrice"),
                                                   "spent": 0.0, "priced": 0.0})
            slot["price"] = slot["price"] if slot["price"] is not None else h.get("currentPrice")
            slot["shares"] += h["quantity"]
            slot["available"] += h.get("available") or 0.0
            slot["settling"] += h.get("settling") or 0.0
            if h.get("avgPrice") is not None:
                slot["spent"] += h["avgPrice"] * h["quantity"]
                slot["priced"] += h["quantity"]
    out = []
    for symbol in sorted(totals):
        slot = totals[symbol]
        spent, priced = slot.pop("spent"), slot.pop("priced")
        out.append({**slot, "cost": spent / priced if priced else None})
    return out


def cash_from_book(data: dict) -> float | None:
    """The cash of the book's sub-accounts summed; None when none reports any."""
    values = [a["cash"] for a in data.get("accounts") or [] if a.get("cash") is not None]
    return sum(values) if values else None


def unrealized(h: Holding) -> float | None:
    """The gain on the holding at its price now; None without a price or a cost."""
    if h.price is None or h.cost is None:
        return None
    return (h.price - h.cost) * h.shares


def day_change(h: Holding, fills: list[dict]) -> float | None:
    """Today's change: the shares held since yesterday from the reference, those bought today
    from their price, and those sold today from the reference to their price."""
    if h.price is None or h.ref is None:
        return None
    mine = [f for f in fills if f["symbol"] == h.symbol]
    bought = [f for f in mine if f["side"] == "buy"]
    sold = [f for f in mine if f["side"] == "sell"]
    change = (h.price - h.ref) * (h.shares - sum(f["shares"] for f in bought))
    change += sum((h.price - f["price"]) * f["shares"] for f in bought)
    change += sum((f["price"] - h.ref) * f["shares"] for f in sold)
    return change


def table(holdings: list[Holding], cash: float | None, fills=(), fee_pct: float = 0.15,
          tax_pct: float = 0.1) -> dict:
    """Each holding's row and the account's totals; ``complete`` is False when a holding has no
    price or no cost, and the totals then leave it out. ``capital`` and the weights need the cash:
    None without it."""
    fills = list(fills)
    stocks = sum(h.price * h.shares for h in holdings if h.price is not None)
    capital = stocks + cash if cash is not None else None
    rows = []
    for h in holdings:
        value = h.price * h.shares if h.price is not None else None
        gain = unrealized(h)
        basis = h.cost * h.shares if h.cost is not None else None
        rows.append({"symbol": h.symbol, "shares": h.shares, "available": h.available, "settling": h.settling,
                     "cost": h.cost, "price": h.price, "ref": h.ref, "value": value,
                     "day": day_change(h, fills), "unrealized": gain,
                     "unrealized_pct": gain / basis if gain is not None and basis else None,
                     "weight": value / capital if value is not None and capital else None,
                     "stop": h.stop,
                     "at_stop": (h.stop - h.cost) * h.shares if h.stop is not None and h.cost is not None else None,
                     "zone": list(h.zone) if h.zone else None})
    known = [r for r in rows if r["unrealized"] is not None]
    gain = sum(r["unrealized"] for r in known)
    basis = sum(r["cost"] * r["shares"] for r in known)
    days = [r["day"] for r in rows if r["day"] is not None]
    sell_costs = sum(r["value"] for r in known) * (fee_pct + tax_pct) / 100
    return {"rows": rows, "capital": capital, "stocks": stocks, "cash": cash,
            "unrealized": gain, "unrealized_pct": gain / basis if basis else None,
            "day": sum(days) if days else None, "sell_costs": sell_costs, "if_sold": gain - sell_costs,
            "complete": len(known) == len(rows)}


def whatif(holdings: list[Holding], cash: float | None, fills=(), fee_pct: float = 0.15, tax_pct: float = 0.1,
           all_pct: float | None = None, pct: dict[str, float] | None = None,
           price: dict[str, float] | None = None) -> dict:
    """``table`` after moving prices: each listing takes one move from its price now, its own
    ``price`` if given, else its own ``pct``, else ``all_pct``. Each row and the total carry
    ``change``, the difference in unrealized gain from now."""
    pct, price = pct or {}, price or {}
    moved = []
    for h in holdings:
        p = h.price
        if h.symbol in price:
            p = price[h.symbol]
        elif p is not None and h.symbol in pct:
            p = p * (1 + pct[h.symbol] / 100)
        elif p is not None and all_pct is not None:
            p = p * (1 + all_pct / 100)
        moved.append(replace(h, price=p))
    before = table(holdings, cash, fills, fee_pct, tax_pct)
    after = table(moved, cash, fills, fee_pct, tax_pct)
    for row, was in zip(after["rows"], before["rows"], strict=True):
        both = row["unrealized"] is not None and was["unrealized"] is not None
        row["change"] = row["unrealized"] - was["unrealized"] if both else None
    changes = [r["change"] for r in after["rows"] if r["change"] is not None]
    after["change"] = sum(changes) if changes else None
    after["complete"] = after["complete"] and before["complete"]
    return after
