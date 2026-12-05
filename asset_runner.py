#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runs run_signal.py for one asset, or for an asset group one member at a time.
Research/alerts only; never places orders.

Every asset goes through this file (ta.yml calls it once):
  - single asset: session gate for its own market, then run_signal.py as before
    (FX/gold, NASDAQ, DOW are checked here; crypto has no gate)
  - group (ALL_LIST, ALL_CRYPTO, ALL_FOREX): each member gets its own session gate
Every skip sends an ntfy notification, so a closed market is never silent.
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
NO_MODEL_NOTE = 'تحلیل اجرا نشد و هیچ مدلی صدا زده نشد؛ توکنی مصرف نشد.'


def session_open(asset):
    """Returns (is_open, message) for one asset."""
    if asset in FOREX_ASSETS:
        return forex_session()
    if asset in INDEX_ASSETS:
        return index_session()
    return True, 'کریپتو ۲۴ ساعته است؛ بدون گیت بازار.'


def notify_ntfy(title, body):
    """Sends an ntfy message. A notification error must not stop the run."""
    try:
        from run_signal import notify
        notify(title, body, 'default', 'hourglass')
    except Exception as exc:
        print(f'ntfy skip-notice failed: {type(exc).__name__}', flush=True)


def run_one(asset):
    child_env = dict(os.environ, TA_ASSET=asset)
    return subprocess.run([sys.executable, 'run_signal.py'], env=child_env).returncode


def main():
    asset = (os.getenv('TA_ASSET') or 'GOLD').strip().upper()

    if asset not in GROUPS:
        is_open, msg = session_open(asset)
        if not is_open:
            print(f'SKIP {asset}: {msg} No model was called.', flush=True)
            notify_ntfy(f'⏸ بازار بسته است | {asset}', msg + '\n' + NO_MODEL_NOTE)
            raise SystemExit(0)
        raise SystemExit(run_one(asset))

    codes, skipped_lines = {}, []
    for member in GROUPS[asset]:
        is_open, msg = session_open(member)
        if not is_open:
            print(f'SKIP {member}: {msg}', flush=True)
            codes[member] = 'skipped'
            skipped_lines.append(f'• {member}: {msg}')
            continue
        print(f'=== {member} ===', flush=True)
        codes[member] = run_one(member)

    if skipped_lines:
        notify_ntfy(f'⏸ برخی دارایی‌ها رد شدند | {asset}',
                    '\n'.join(skipped_lines) + '\n' + NO_MODEL_NOTE)

    failed = [m for m, c in codes.items() if c not in ('skipped', 0)]
    skipped = [m for m, c in codes.items() if c == 'skipped']
    print(f'{asset}: failed={len(failed)} skipped={len(skipped)} of {len(codes)}', flush=True)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
