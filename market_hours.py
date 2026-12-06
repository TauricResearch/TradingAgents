# market_hours.py: weekly session rules.
# Research/alerts only; never places orders.
# forex_session: FX and gold, closed from Friday 17:00 New York time until Sunday 17:00 New York time.
# index_session: NASDAQ and DOW cash hours, Monday to Friday 09:30 to 16:00 New York time.
# Using New York local time (zoneinfo) keeps the rules right across US DST changes.
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

NY = ZoneInfo('America/New_York')
TEHRAN = ZoneInfo('Asia/Tehran')


def _fmt(ts: dt.datetime) -> str:
    return ts.strftime('%Y-%m-%d %H:%M')


def _clock_line(now_utc: dt.datetime) -> str:
    ny = now_utc.astimezone(NY)
    tehran = now_utc.astimezone(TEHRAN)
    return f'اکنون: تهران {_fmt(tehran)} | نیویورک {_fmt(ny)}'


def forex_session(now=None):
    """Returns (is_open, message) for the weekly FX/gold session.

    Holidays are not listed here. The live feed's `state` field stays the final check.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = now.astimezone(NY)
    weekday, hour = ny.weekday(), ny.hour  # Mon=0 ... Fri=4, Sat=5, Sun=6

    if weekday == 5:
        return False, (
            'بازار فارکس و طلا شنبه بسته است.\n'
            + _clock_line(now)
            + '\nبازگشایی مرجع: یکشنبه 17:00 نیویورک.'
        )
    if weekday == 4 and hour >= 17:
        return False, (
            'بازار فارکس و طلا از جمعه 17:00 نیویورک بسته شده است.\n'
            + _clock_line(now)
            + '\nبازگشایی مرجع: یکشنبه 17:00 نیویورک.'
        )
    if weekday == 6 and hour < 17:
        return False, (
            'بازار فارکس و طلا تا یکشنبه 17:00 نیویورک باز نمی‌شود.\n'
            + _clock_line(now)
        )
    return True, 'بازار فارکس و طلا باز است.\n' + _clock_line(now)


def index_session(now=None):
    """Returns (is_open, message) for NASDAQ and DOW cash hours.

    Exchange holidays are not listed here. The live feed's `state` field stays the final check.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = now.astimezone(NY)
    if ny.weekday() >= 5:
        return False, 'بازار شاخص‌ها آخر هفته بسته است.\n' + _clock_line(now)
    minutes = ny.hour * 60 + ny.minute
    if 9 * 60 + 30 <= minutes < 16 * 60:
        return True, 'بازار شاخص‌ها در ساعت نقدی باز است.\n' + _clock_line(now)
    return False, (
        'بازار شاخص‌ها خارج از ساعت نقدی 09:30 تا 16:00 نیویورک است.\n'
        + _clock_line(now)
    )
