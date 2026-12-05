#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runs run_signal.py for one asset, or for an asset group one member at a time.
Research/alerts only; never places orders.

Single assets and ALL keep their old behaviour: this file only calls run_signal.py.
Groups: ALL_LIST, ALL_CRYPTO, ALL_FOREX. Each member is gated by its own market session:
  FX and gold: forex_session; NASDAQ and DOW: index_session; crypto: no gate.
"""
import os
import subprocess
import sys

from market_hours import forex_session, index_session

GROUPS = {
    'ALL_LIST': ['GOLD', 'XAUT', 'GBPUSD', 'EURUSD', 'NASDAQ', 'DOW',
                 'BTC', 'ETH', 'SOL', 'TRX', 'XRP', 'DOGE', 'ADA'],
    'ALL_CRYPTO': ['BTC', 'ETH', 'SOL', 'TRX', 'XRP', 'DOGE', 'ADA'],
    'ALL_FOREX': ['GOLD', 'GBPUSD', 'EURUSD', 'NASDAQ', 'DOW'],
}
FOREX_ASSETS = {'GOLD', 'GBPUSD', 'EURUSD'}
INDEX_ASSETS = {'NASDAQ', 'DOW'}


def session_open(asset):
    """Returns (is_open, message) for one asset inside a group."""
    if asset in FOREX_ASSETS:
        return forex_session()
    if asset in INDEX_ASSETS:
        return index_session()
    return True, 'کریپتو ۲۴ ساعته است؛ بدون گیت بازار.'


def run_one(asset):
    child_env = dict(os.environ, TA_ASSET=asset)
    return subprocess.run([sys.executable, 'run_signal.py'], env=child_env).returncode


def main():
    asset = (os.getenv('TA_ASSET') or 'GOLD').strip().upper()
    if asset not in GROUPS:
        raise SystemExit(run_one(asset))

    codes = {}
    for member in GROUPS[asset]:
        is_open, msg = session_open(member)
        if not is_open:
            print(f'SKIP {member}: {msg}', flush=True)
            codes[member] = 'skipped'
            continue
        print(f'=== {member} ===', flush=True)
        codes[member] = run_one(member)

    failed = [m for m, c in codes.items() if c not in ('skipped', 0)]
    skipped = [m for m, c in codes.items() if c == 'skipped']
    print(f'{asset}: failed={len(failed)} skipped={len(skipped)} of {len(codes)}', flush=True)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
