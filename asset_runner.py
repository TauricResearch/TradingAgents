#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runs run_signal.py for one asset, or for an asset group one member at a time.
Research/alerts only; never places orders.

Every run sends an ntfy message, whatever happens:
  - market closed  -> skip notice (no model is called)
  - model run      -> "soon" notice, wait TA_PRE_NOTICE_SECONDS, then run_signal.py
  - engine failure -> failure notice
  - group          -> one summary notice at the end, always
"""
import os
import subprocess
import sys
import time

from market_hours import forex_session, index_session

GROUPS = {
    'ALL_LIST': ['GOLD', 'XAUT', 'GBPUSD', 'EURUSD', 'NASDAQ', 'DOW',
                 'BTC', 'ETH', 'SOL', 'TRX', 'XRP', 'DOGE', 'ADA'],
    'ALL_CRYPTO': ['BTC', 'ETH', 'SOL', 'TRX', 'XRP', 'DOGE', 'ADA'],
    'ALL_FOREX': ['GOLD', 'GBPUSD', 'EURUSD', 'NASDAQ', 'DOW'],
}
FOREX_ASSETS = {'GOLD', 'GBPUSD', 'EURUSD'}
INDEX_ASSETS = {'NASDAQ', 'DOW'}
PRE_NOTICE_SECONDS = int(os.getenv('TA_PRE_NOTICE_SECONDS', '240'))  # 4 minutes
NO_MODEL_NOTE = 'تحلیل اجرا نشد و هیچ مدلی صدا زده نشد؛ توکنی مصرف نشد.'


def session_open(asset):
    """Returns (is_open, message) for one asset."""
    if asset in FOREX_ASSETS:
        return forex_session()
    if asset in INDEX_ASSETS:
        return index_session()
    return True, 'کریپتو ۲۴ ساعته است؛ بدون گیت بازار.'


def notify_ntfy(title, body, priority='default', tag='bell'):
    """Sends an ntfy message. A notification error must not stop the run."""
    try:
        from run_signal import notify
        notify(title, body, priority, tag)
    except Exception as exc:
        print(f'ntfy notice failed: {type(exc).__name__}', flush=True)


def pre_notice(asset):
    timeframe = os.getenv('TA_TIMEFRAME', '30m')
    notify_ntfy(
        f'🔔 سیگنال به‌زودی آماده و ارسال می‌شود | {asset}',
        f'با احترام، تحلیل {asset} (تایم‌فریم {timeframe}) در حال انجام است.\n'
        f'حدود {PRE_NOTICE_SECONDS // 60} تا ۵ دقیقهٔ دیگر سیگنال، نقاط ورود و خروج ارسال می‌شود.',
    )


def run_one(asset):
    """Runs one asset through run_signal.py. Sends a notice first and a failure notice on error."""
    pre_notice(asset)
    time.sleep(PRE_NOTICE_SECONDS)
    child_env = dict(os.environ, TA_ASSET=asset)
    code = subprocess.run([sys.executable, 'run_signal.py'], env=child_env).returncode
    if code != 0:
        notify_ntfy(f'⚠️ هیچ موتوری فعال نشد | {asset}',
                    'تحلیل با خطا پایان یافت؛ لاگ GitHub Actions را بررسی کنید.',
                    'high', 'warning')
    return code


def main():
    asset = (os.getenv('TA_ASSET') or 'GOLD').strip().upper()

    if asset not in GROUPS:
        is_open, msg = session_open(asset)
        if not is_open:
            print(f'SKIP {asset}: {msg} No model was called.', flush=True)
            notify_ntfy(f'⏸ بازار بسته است | {asset}', msg + '\n' + NO_MODEL_NOTE)
            raise SystemExit(0)
        raise SystemExit(run_one(asset))

    codes, lines = {}, []
    for member in GROUPS[asset]:
        is_open, msg = session_open(member)
        if not is_open:
            print(f'SKIP {member}: {msg}', flush=True)
            codes[member] = 'skipped'
            lines.append(f'⏸ {member}: {msg}')
            continue
        print(f'=== {member} ===', flush=True)
        codes[member] = run_one(member)
        lines.append(f'{"✅" if codes[member] == 0 else "⚠️"} {member}: '
                     f'{"سیگنال ارسال شد" if codes[member] == 0 else "خطا در تحلیل"}')

    failed = [m for m, c in codes.items() if c not in ('skipped', 0)]
    skipped = [m for m, c in codes.items() if c == 'skipped']
    summary = (f'اجرا شدند: {len(codes) - len(skipped) - len(failed)} | '
               f'خطا: {len(failed)} | رد شدند: {len(skipped)} از {len(codes)}')
    notify_ntfy(f'📋 خلاصهٔ اجرا | {asset}',
                '\n'.join(lines) + '\n' + summary + ('' if not skipped else '\n' + NO_MODEL_NOTE),
                'high' if failed else 'default', 'clipboard')
    print(f'{asset}: failed={len(failed)} skipped={len(skipped)} of {len(codes)}', flush=True)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
