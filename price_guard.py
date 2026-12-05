# price_guard.py: confirms a signal only when the live price is close to the entry.
# Research/alerts only; never places orders.
from __future__ import annotations

PRICE_GUARD_LIMIT_PCT = 0.5  # balanced: max distance between entry and live mid price, in percent


def check_entry_band(side, entry, live_price, limit_pct=PRICE_GUARD_LIMIT_PCT):
    """Returns (confirmed, drift_pct, message).

    side: 'BUY' | 'SELL' | 'HOLD'. HOLD is never confirmed here.
    entry: the entry price the signal was built on.
    live_price: the current mid price from the feed (None if it could not be read).
    A missing or invalid live price never confirms the signal.
    """
    if side not in ('BUY', 'SELL'):
        return False, None, 'سیگنال خنثی است؛ نیازی به تأیید بازه نیست.'
    try:
        entry = float(entry)
        live = float(live_price)
    except (TypeError, ValueError):
        return False, None, 'قیمت لحظه‌ای یا ورودی معتبر نیست؛ سیگنال تأیید نشد.'
    if entry <= 0 or live <= 0:
        return False, None, 'قیمت لحظه‌ای دریافت نشد؛ سیگنال تأیید نشد.'

    drift = abs(live - entry) / entry * 100.0
    if drift <= limit_pct:
        return True, drift, f'بازهٔ ورودی تأیید شد (اختلاف {drift:.2f}٪ با قیمت لحظه‌ای).'
    return False, drift, (
        f'بازهٔ ورودی تأیید نشد: قیمت لحظه‌ای {drift:.2f}٪ از ورودی دور است '
        f'(حد مجاز {limit_pct}٪).')
