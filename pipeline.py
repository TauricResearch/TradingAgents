#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pipeline core: analysts (parallel) -> debate rounds -> judge -> deterministic rules.

Model calls are injected as plain callables, so this module never touches the network
and never invents a number. All prices, stops, targets and scores come from signal_rules.
Not wired into run_signal.py yet.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import signal_rules as sr

STALE_QUOTE_S = 60       # quote older than this is flagged
MIN_AGREEMENT = 0.6      # analyst agreement below this is flagged


@dataclass
class Market:
    symbol: str
    bid: float
    ask: float
    atr: float
    swing: float | None = None
    structure: tuple = ()
    price_start: float | None = None
    price_end: float | None = None
    whale_side: str | None = None
    quote_age_s: float = 0.0


class Ledger:
    """Monthly cost budget in toman. Thread-safe for charges."""

    def __init__(self, budget_toman: int):
        self.budget = budget_toman
        self.spent = 0
        self._lock = threading.Lock()

    def can_spend(self, amount: int) -> bool:
        return self.spent + amount <= self.budget

    def charge(self, amount: int) -> None:
        with self._lock:
            self.spent += amount

    def remaining(self) -> int:
        return self.budget - self.spent


@dataclass
class Result:
    kind: str                      # 'SIGNAL' | 'REJECT' | 'NO_SIGNAL'
    value: object                  # score when SIGNAL, reason otherwise
    details: dict = field(default_factory=dict)


def run_pipeline(tier, market, analysts, debaters, judge, ledger, est_cost_toman=0) -> Result:
    """analysts: list of f(market) -> {'side', 'target'?}
    debaters:  f(market, state, round_no) -> {'side'} or None if unresolved
    judge:     f(market, state, debate_log) -> {'side', 'target'?}
    """
    cfg = sr.TIERS[tier]  # unknown tier raises KeyError on purpose
    if not ledger.can_spend(est_cost_toman):
        return Result('NO_SIGNAL', 'budget_exhausted')

    flags = []
    if market.quote_age_s > STALE_QUOTE_S:
        flags.append('stale_quote')

    with ThreadPoolExecutor(max_workers=max(1, len(analysts))) as pool:
        votes = list(pool.map(lambda f: f(market), analysts))
    ledger.charge(est_cost_toman)

    cons_side, agreement = sr.consensus([v.get('side', sr.HOLD) for v in votes])
    if agreement < MIN_AGREEMENT:
        flags.append('low_agreement')

    state = {'votes': votes, 'consensus': cons_side}
    debate_log = [debaters(market, state, r) for r in range(cfg['debate_rounds'])]
    if any(d is None for d in debate_log):
        flags.append('debate_unresolved')

    verdict = judge(market, state, debate_log) or {}
    side = verdict.get('side', sr.HOLD)
    if side not in (sr.BUY, sr.SELL):
        return Result('NO_SIGNAL', 'no_side')

    entry = sr.entry_price(side, market.bid, market.ask)
    sl, stop_err = sr.build_stop(side, entry, market.atr, market.swing)
    hard = [stop_err]
    targets = None
    if sl is not None:
        hard.append(sr.check_risk(side, entry, sl, market.atr))
        targets, rr_err = sr.build_targets(side, entry, sl, market.structure)
        hard.append(rr_err)
    hard.append(sr.target_hard_flag(side, entry, verdict.get('target')))

    flags.append(sr.whale_flag(side, market.whale_side))
    flags.append(sr.drift_flag(market.price_start, market.price_end))
    flags = [f for f in flags if f]

    kind, value = sr.decide(side, flags, hard, tier)
    details = {'side': side, 'entry': entry, 'sl': sl, 'targets': targets,
               'flags': flags, 'agreement': agreement}
    return Result(kind, value, details)


if __name__ == '__main__':
    # Self-test with fake, injected analysts. Run from the repo root: python pipeline.py
    def bull(m):
        return {'side': sr.BUY}

    def debate_ok(m, s, r):
        return {'side': sr.BUY}

    def judge_buy(m, s, log):
        return {'side': sr.BUY, 'target': 105.0}

    m = Market('GOLD', bid=99.8, ask=100.0, atr=1.0, swing=98.5,
               structure=(103.0,), price_start=100.0, price_end=100.0)

    r = run_pipeline('VIP', m, [bull, bull, bull], debate_ok, judge_buy, Ledger(500_000))
    assert r.kind == 'SIGNAL' and r.value == 100, r
    assert r.details['sl'] == 98.0 and r.details['targets'][0] == 102.0, r.details

    r = run_pipeline('VIP', m, [bull], debate_ok, judge_buy, Ledger(0), est_cost_toman=1)
    assert r == Result('NO_SIGNAL', 'budget_exhausted'), r

    def judge_bad_target(m, s, log):
        return {'side': sr.BUY, 'target': 95.0}
    r = run_pipeline('VIP', m, [bull, bull], debate_ok, judge_bad_target, Ledger(500_000))
    assert r.kind == 'REJECT' and r.value == 'target_wrong_side', r

    stale = Market('GOLD', bid=99.8, ask=100.0, atr=1.0, swing=98.5,
                   structure=(103.0,), quote_age_s=120)
    r = run_pipeline('NORMAL', stale, [bull, bull, bull], debate_ok, judge_buy, Ledger(250_000))
    assert r.kind == 'SIGNAL' and r.value == 80, r

    print('pipeline: all checks passed')
