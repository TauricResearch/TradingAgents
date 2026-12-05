# market_hours.py: weekly session rules.
# Research/alerts only; never places orders.
# forex_session: FX and gold, closed from Friday 17:00 New York time until Sunday 17:00 New York time.
# index_session: NASDAQ and DOW cash hours, Monday to Friday 09:30 to 16:00 New York time.
# Using New York local time (zoneinfo) keeps the rules right across US DST changes.
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

NY = ZoneInfo('America/New_York')


def forex_session(now=None):
    """Returns (is_open, message) for the weekly FX/gold session.

    Holidays are not listed here. The live feed's `state` field stays the final check.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = now.astimezone(NY)
    weekday, hour = ny.weekday(), ny.hour  # Mon=0 ... Fri=4, Sat=5, Sun=6

    if weekday == 5:
        return False, 'بازار فارکس و طلا شنبه بسته است.'
    if weekday == 4 and hour >= 17:
        return False, 'بازار فارکس و طلا از جمعه ساعت ۱۷ نیویورک بسته شده است.'
    if weekday == 6 and hour < 17:
        return False, 'بازار فارکس و طلا تا یکشنبه ساعت ۱۷ نیویورک باز نمی‌شود.'
    return True, 'بازار فارکس و طلا باز است.'


def index_session(now=None):
    """Returns (is_open, message) for NASDAQ and DOW cash hours.

    Exchange holidays are not listed here. The live feed's `state` field stays the final check.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    ny = now.astimezone(NY)
    if ny.weekday() >= 5:
        return False, 'بازار شاخص‌ها آخر هفته بسته است.'
    minutes = ny.hour * 60 + ny.minute
    if 9 * 60 + 30 <= minutes < 16 * 60:
        return True, 'بازار شاخص‌ها در ساعت نقدی باز است.'
    return False, 'بازار شاخص‌ها خارج از ساعت نقدی ۹:۳۰ تا ۱۶:۰۰ نیویورک است.'
