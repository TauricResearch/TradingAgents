# signal_hook.py: one entry point for run_signal.py. Does not edit run_signal.py.
# Research/alerts only; never places orders.
from __future__ import annotations

import xsignal
import positioning


def build_inputs(asset, severity, minutes_to_event, sources, age_min, market_open,
                 plan, grok_text, x_bias=None):
    """Returns (x_text_block, rows) for the agents and the weighted vote.

    x_bias: the direction Grok reported ('BUY' | 'SELL' | None). Only a real
    direction adds an X row; NEUTRAL or missing data adds nothing, so it
    cannot pull the score toward zero by itself.
    rows is a list of (bias, weight) for positioning.weighted_consensus.
    """
    level, mult, reason = xsignal.x_level(
        severity, minutes_to_event, sources, age_min, market_open, plan)
    x_text = xsignal.x_block(level, mult, reason, grok_text or '')

    rows = []
    if x_bias in ('BUY', 'SELL') and mult > 0:
        rows.append(xsignal.x_row(x_bias, mult))
    cot = positioning.cot_bias(asset)
    if cot is not None:
        event_hit = severity in ('red', 'orange') and minutes_to_event is not None \
            and -30 <= minutes_to_event <= 60
        cot_w = positioning.TA_COT_WEIGHT_EVENT if event_hit else positioning.TA_COT_WEIGHT
        rows.append((cot, cot_w))
    return x_text, rows


def consensus_score(rows):
    """Score in [-1, +1]. Positive leans BUY, negative leans SELL. Empty input gives 0."""
    return positioning.weighted_consensus(rows)
