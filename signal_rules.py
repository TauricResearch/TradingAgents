#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قواعد قطعی سیگنال: ورود، حد ضرر، اهداف، اجماع، نمره و تصمیم نهایی.

این ماژول بدون شبکه و بدون مدل زبانی است. مدل‌ها فقط جهت و استدلال می‌دهند؛
هر عدد قیمت و هر تصمیم نهایی را همین فایل می‌سازد.
"""
from __future__ import annotations

BUY, SELL, HOLD = 'BUY', 'SELL', 'HOLD'

SL_ATR_BUFFER = 0.5        # فاصلهٔ SL از آخرین سوئینگ مهم، بر حسب ATR
MIN_RISK_ATR = 1.2         # ریسک کمتر از این، سیگنال نویز است
MAX_RISK_ATR = 2.5         # ریسک بیشتر از این، سیگنال نامعقول است
MIN_RR_TP1 = 1.0           # RR تا TP1 باید دست‌کم این باشد
DRIFT_LIMIT_PCT = 0.3      # جابه‌جایی قیمت در حین تحلیل (درصد)

# جریمهٔ هر فلگ از ۱۰۰. فلگ‌های سخت (HARD_REJECTS) جریمه نمی‌گیرند؛ سیگنال را رد می‌کنند.
PENALTIES = {
    'whale_opposed': 15,       # جریان نهنگ‌ها خلاف جهت است
    'debate_unresolved': 10,   # مناظره بدون نتیجهٔ روشن
    'price_drift': 20,         # قیمت در حین تحلیل بیش از حد جابه‌جا شد
    'stale_quote': 20,         # قیمت قدیمی است
    'low_agreement': 15,       # اجماع مدل‌ها ضعیف است
}
HARD_REJECTS = ('target_wrong_side', 'risk_out_of_range', 'rr_too_low', 'no_swing', 'no_side')

# تعرفه‌ها. بودجه‌ها سقف هزینهٔ مدل‌اند (ماهانه، تومان) و قیمت هر سیگنال جداست.
# min_score: VIP فقط سیگنال‌های با نمرهٔ بالا را می‌گیرد؛ نرمال آستانهٔ پایین‌تری دارد.
TIERS = {
    'VIP': {
        'price_toman': 500,
        'budget_toman_monthly': 500_000,
        'debate_rounds': 2,
        'model': 'strong',
        'min_score': 70,
    },
    'NORMAL': {
        'price_toman': 500,
        'budget_toman_monthly': 250_000,
        'debate_rounds': 1,
        'model': 'cheap',
        'min_score': 50,
    },
}


def entry_price(side, bid, ask):
    """خرید با ask و فروش با bid، یعنی قیمتی که واقعاً می‌شد پر کرد."""
    if side == BUY:
        return float(ask)
    if side == SELL:
        return float(bid)
    return None


def consensus(sides):
    """رأی اکثریت. مساوی یا بدون رأی واضح یعنی HOLD. سهم اجماع در بازهٔ ۰ تا ۱ برمی‌گردد."""
    if not sides:
        return HOLD, 0.0
    buy, sell = sides.count(BUY), sides.count(SELL)
    if buy == sell:
        return HOLD, 0.0
    side = BUY if buy > sell else SELL
    return side, max(buy, sell) / len(sides)


def _round_to(price, step):
    return round(price / step) * step


def build_stop(side, entry, atr, swing, round_step=None, nudge=None):
    """SL بیرون از آخرین سوئینگ مهم به‌اضافهٔ بافر ATR.

    اگر SL روی عدد گرد بیفتد، به اندازهٔ nudge دورتر از آن قرار می‌گیرد.
    """
    if swing is None or not atr or atr <= 0:
        return None, 'no_swing'
    raw = swing - SL_ATR_BUFFER * atr if side == BUY else swing + SL_ATR_BUFFER * atr
    sl = raw
    if round_step and nudge:
        near = _round_to(raw, round_step)
        if abs(raw - near) < 0.1 * atr:
            sl = near - nudge if side == BUY else near + nudge
    return round(sl, 6), None


def check_risk(side, entry, sl, atr):
    """اعتبار فاصلهٔ ورود تا SL. برمی‌گرداند علت رد یا None."""
    if side == BUY and sl >= entry:
        return 'risk_out_of_range'
    if side == SELL and sl <= entry:
        return 'risk_out_of_range'
    risk = abs(entry - sl)
    if not (MIN_RISK_ATR * atr <= risk <= MAX_RISK_ATR * atr):
        return 'risk_out_of_range'
    return None


def build_targets(side, entry, sl, structure=()):
    """TP1 تا TP3 بر پایهٔ R.

    اگر سطح ساختاری بین فاصلهٔ قبلی و k×R باشد، همان سطح هدف می‌شود.
    برمی‌گرداند (لیست هدف‌ها، علت رد یا None).
    """
    sign = 1 if side == BUY else -1
    risk = abs(entry - sl)
    ahead = sorted(abs(p - entry) for p in structure if (p - entry) * sign > 0)
    targets, prev = [], 0.0
    for k in (1, 2, 3):
        dist = k * risk
        between = [d for d in ahead if prev < d < dist]
        if between:
            dist = between[0]
        targets.append(round(entry + sign * dist, 6))
        prev = dist
    rr1 = abs(targets[0] - entry) / risk
    if rr1 < MIN_RR_TP1:
        return targets, 'rr_too_low'
    return targets, None


def whale_flag(side, whale_side):
    """اگر جریان نهنگ‌ها خلاف جهت سیگنال باشد، فلگ می‌گیرد."""
    return 'whale_opposed' if whale_side in (BUY, SELL) and whale_side != side else None


def drift_flag(price_start, price_end):
    if not price_start:
        return None
    pct = abs(price_end - price_start) / price_start * 100
    return 'price_drift' if pct > DRIFT_LIMIT_PCT else None


def target_hard_flag(side, entry, analyst_target):
    """هدف مدل در جهت مخالف سیگنال، سیگنال را رد می‌کند."""
    if analyst_target is None:
        return None
    if side == BUY and analyst_target <= entry:
        return 'target_wrong_side'
    if side == SELL and analyst_target >= entry:
        return 'target_wrong_side'
    return None


def score(flags):
    return max(0, 100 - sum(PENALTIES.get(f, 0) for f in flags))


def decide(side, flags, hard, tier='NORMAL'):
    """تصمیم نهایی: ('SIGNAL', نمره) یا ('REJECT', علت) یا ('NO_SIGNAL', علت).

    آستانهٔ نمره از تعرفهٔ همان tier می‌آید.
    """
    if side not in (BUY, SELL):
        return 'NO_SIGNAL', 'no_side'
    for reason in hard:
        if reason:
            return 'REJECT', reason
    s = score(flags)
    min_score = TIERS[tier]['min_score']
    if s < min_score:
        return 'REJECT', f'score_{s}_below_{min_score}'
    return 'SIGNAL', s


if __name__ == '__main__':
    # خودآزمایی سریع؛ اجرا: python signal_rules.py
    assert consensus([BUY, BUY, SELL, HOLD]) == (BUY, 0.5)
    assert consensus([BUY, SELL]) == (HOLD, 0.0)
    assert entry_price(BUY, 100, 101) == 101 and entry_price(SELL, 100, 101) == 100
    t, err = build_targets(BUY, 100, 98, structure=[103.0])
    assert err is None and t == [102.0, 103.0, 106.0], t
    assert target_hard_flag(SELL, 3755, 4045.0) == 'target_wrong_side'
    assert decide(BUY, ['whale_opposed'], [None], 'NORMAL') == ('SIGNAL', 85)
    assert decide(BUY, ['whale_opposed'], [None], 'VIP') == ('SIGNAL', 85)
    assert decide(BUY, ['debate_unresolved', 'low_agreement', 'whale_opposed'], [None], 'VIP')[0] == 'REJECT'
    assert decide(BUY, ['stale_quote', 'price_drift', 'whale_opposed'], [None], 'NORMAL')[0] == 'REJECT'
    print('signal_rules: all checks passed')
