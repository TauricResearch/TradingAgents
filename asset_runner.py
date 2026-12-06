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

# Cost/budget defaults are estimates and can be overridden from repository vars/secrets.
USD_TO_TOMAN = float(os.getenv('TA_USD_TO_TOMAN', '85000'))
NORMAL_MIN_USD = float(os.getenv('TA_COST_NORMAL_MIN_USD', '0.03'))
NORMAL_MAX_USD = float(os.getenv('TA_COST_NORMAL_MAX_USD', '0.18'))
VIP_MIN_USD = float(os.getenv('TA_COST_VIP_MIN_USD', '0.20'))
VIP_MAX_USD = float(os.getenv('TA_COST_VIP_MAX_USD', '1.20'))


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
    except Exception:
        print('ntfy notice failed', flush=True)


def toman(usd):
    return int(round(float(usd) * USD_TO_TOMAN))


def money_line(usd):
    return f'${usd:.3f} (~{toman(usd):,} تومان)'


def budget_report(plan, elapsed_sec, minutes):
    """Human-friendly per-run budget/cost snapshot for ntfy."""
    n_mid = (NORMAL_MIN_USD + NORMAL_MAX_USD) / 2.0
    v_mid = (VIP_MIN_USD + VIP_MAX_USD) / 2.0
    selected_mid = n_mid if plan == 'NORMAL' else v_mid

    # Optional tiny duration factor: if runtime is longer than 2 minutes,
    # increase estimate by up to 15% (kept conservative).
    extra = max(0.0, min(0.15, (elapsed_sec - 120.0) / 1200.0))
    selected_est = selected_mid * (1.0 + extra)

    save_vs_vip = max(0.0, v_mid - n_mid)
    premium_vs_normal = max(0.0, v_mid - n_mid)

    return (
        f'⏱ زمان اجرای همین ران: {elapsed_sec:.1f} ثانیه\n'
        f'⌛ پنجره انتظار سیگنال: {minutes} دقیقه\n'
        f'🧭 پلن انتخابی: {plan}\n'
        f'💸 هزینه تخمینی همین اجرا ({plan}): {money_line(selected_est)}\n'
        f'📦 بودجه NORMAL هر اجرا: {money_line(NORMAL_MIN_USD)} تا {money_line(NORMAL_MAX_USD)}\n'
        f'🏆 بودجه VIP هر اجرا: {money_line(VIP_MIN_USD)} تا {money_line(VIP_MAX_USD)}\n'
        f'📊 اختلاف میانگین NORMAL↔VIP: {money_line(premium_vs_normal)}\n'
        f'✅ صرفه‌جویی تقریبی با NORMAL نسبت به VIP: {money_line(save_vs_vip)}'
    )


def pre_notice(asset):
    minutes = int(os.getenv('TA_SIGNAL_WINDOW_MINUTES', '30') or '30')
    plan = (os.getenv('TA_PLAN') or 'NORMAL').strip().upper()
    notify_ntfy(
        f'🔔 سیگنال به‌زودی آماده و ارسال می‌شود | {asset}',
        f'با احترام، تحلیل {asset} در حال انجام است.\n'
        f'انتظار ارسال سیگنال: حدود {minutes} دقیقه.\n'
        f'پلن اجرا: {plan}.',
    )


def run_one(asset):
    """Runs one asset through run_signal.py. Sends a notice first and a failure notice on error."""
    pre_notice(asset)
    time.sleep(PRE_NOTICE_SECONDS)
    child_env = dict(os.environ, TA_ASSET=asset)
    plan = (child_env.get('TA_PLAN') or 'NORMAL').strip().upper()
    minutes = int(child_env.get('TA_SIGNAL_WINDOW_MINUTES', '30') or '30')

    t0 = time.monotonic()
    code = subprocess.run([sys.executable, 'run_signal.py'], env=child_env).returncode
    elapsed = time.monotonic() - t0
    cost_text = budget_report(plan, elapsed, minutes)

    if code != 0:
        notify_ntfy(f'⚠️ هیچ موتوری فعال نشد | {asset}',
                    'تحلیل با خطا پایان یافت؛ لاگ GitHub Actions را بررسی کنید.\n\n' + cost_text,
                    'high', 'warning')
    else:
        # send right after signal run so it appears "next to" the signal notifications
        notify_ntfy(f'💸 گزارش هزینه اجرا | {asset}', cost_text, 'default', 'money_with_wings')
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
