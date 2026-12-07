#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Compact + premium Persian ntfy cards.
- Card #1: short executive signal (big, clean, actionable)
- Card #2: engine report (compact technical details)
"""

import json
import os
import sys
import urllib.request

FA = str.maketrans('0123456789.-', '۰۱۲۳۴۵۶۷۸۹٫-')
SEP = '━━━━━━━━━━━━━━━━━━'
ICON = {'Claude': '🟣', 'Grok': '⚫', 'Gemini': '🔵', 'OpenAI': '🟢'}
DIR = {
    'BUY': ('🟢', 'BUY', 'خرید'),
    'SELL': ('🔴', 'SELL', 'فروش'),
}
DISCLAIMER = '⚠️ این خروجی تحلیل است؛ مدیریت ریسک الزامی است.'


def fa(x):
    return str(x).translate(FA)


def _cut(text, limit=3800):
    raw = str(text).encode('utf-8')
    return text if len(raw) <= limit else raw[:limit].decode('utf-8', 'ignore') + '\n…'


def _who(v):
    model = v.get('model')
    return f"{v.get('engine', 'Engine')} ({model})" if model else v.get('engine', 'Engine')


def _fmt_price(x):
    if x is None:
        return '—'
    try:
        x = float(x)
        if abs(x) >= 100:
            s = f"{x:.2f}"
        else:
            s = f"{x:.5f}"
        return fa(s)
    except Exception:
        return fa(x)


def _to_float(x):
    try:
        return float(x)
    except Exception:
        return None


def _forced_bias(sig):
    """Always return BUY/SELL (never neutral)."""
    d = str(sig.get('direction', '')).upper().strip()
    if d in ('BUY', 'SELL'):
        return d

    b = str(sig.get('bias', '')).upper().strip()
    if b in ('BUY', 'SELL'):
        return b

    target = _to_float(sig.get('price_target'))
    ref = _to_float(sig.get('reference_price')) or _to_float(sig.get('entry')) or _to_float(sig.get('price'))
    if target is not None and ref is not None:
        return 'BUY' if target >= ref else 'SELL'

    score = _to_float(sig.get('score'))
    if score is not None:
        return 'BUY' if score >= 50 else 'SELL'

    return 'BUY'


def _action(sig):
    """ENTRY or WAIT, independent from bias."""
    a = str(sig.get('action', '')).upper().strip()
    if a in ('ENTRY', 'WAIT'):
        return a
    d = str(sig.get('direction', '')).upper().strip()
    return 'ENTRY' if d in ('BUY', 'SELL') else 'WAIT'


def _cost_text(sig):
    for key in ('real_cost_toman', 'run_cost_toman', 'api_cost_toman', 'real_cost'):
        if key in sig and sig.get(key) not in (None, '', 'None'):
            return f"{fa(sig.get(key))} تومان"
    st = sig.get('cost_status')
    if st:
        return str(st)
    return 'نامشخص (TA_USAGE_CSV_PATH/usage فایل چک شود)'


def _engine_vote_line(v, bias):
    ic = ICON.get(v.get('engine'), '▫️')
    if 'error' in v:
        return f"{ic} {_who(v)}: ⛔ {v.get('error')}"
    vd = str(v.get('direction', '')).upper()
    ok = '✅' if vd == bias else '↔️'
    conf = fa(v.get('confidence', '؟'))
    return f"{ic} {_who(v)}: {ok} {vd or '—'} | {conf}%"


def build_card(sig, votes, whale_lines=()):
    bias = _forced_bias(sig)
    action = _action(sig)
    dot, en, fa_dir = DIR[bias]

    symbol = sig.get('symbol', '—')
    label = sig.get('label', '—')
    tf = sig.get('timeframe', '—')
    score = fa(sig.get('score', '—'))

    entry = _fmt_price(sig.get('entry'))
    sl = _fmt_price(sig.get('sl'))
    tps = sig.get('tps') or []
    tp1 = _fmt_price(tps[0]) if tps else '—'
    ref = _fmt_price(sig.get('reference_price') or sig.get('price'))
    target = _fmt_price(sig.get('price_target'))

    tested = sum(1 for v in votes if 'error' not in v)
    agrees = sum(1 for v in votes if 'error' not in v and str(v.get('direction', '')).upper() == bias)
    total = len(votes)

    act_fa = 'ورود' if action == 'ENTRY' else 'صبر'
    cost_line = _cost_text(sig)

    lines = [
        f"🏆 {symbol} SIGNAL | {score}/100",
        SEP,
        f"🧭 جهت غالب: {dot} {fa_dir} ({en})",
        f"🎬 اکشن: {act_fa} ({action})",
        f"⏱ تایم‌فریم: {tf} | 💎 {label}",
        SEP,
        f"📍 Entry: {entry} | 🛑 SL: {sl} | 🎯 TP1: {tp1}",
        f"📌 Ref: {ref} | Target: {target}",
        SEP,
        f"🤖 اجماع موتور: {fa(agrees)}/{fa(tested)} | تست‌شده: {fa(tested)}/{fa(total)}",
        f"💰 هزینه اجرای این ران: {cost_line}",
    ]

    for v in votes[:4]:
        lines.append(_engine_vote_line(v, bias))

    if whale_lines:
        lines.append(SEP)
        lines.extend(list(whale_lines)[:2])

    lines += [SEP, DISCLAIMER]
    return '\n'.join(lines)


def build_report(sig, votes, whale_lines=()):
    bias = _forced_bias(sig)
    action = _action(sig)
    lines = [
        f"📋 گزارش فنی {sig.get('symbol', '—')} · {sig.get('timeframe', '—')}",
        f"Bias={bias} | Action={action}",
        SEP,
    ]

    for v in votes:
        lines.append(_engine_vote_line(v, bias))
        reason = (v.get('reason') or v.get('analysis') or '').strip()
        if reason:
            lines.append("↳ " + reason[:260] + ('…' if len(reason) > 260 else ''))
        lines.append(SEP)

    if whale_lines:
        lines.extend(list(whale_lines)[:6])
        lines.append(SEP)

    lines.append(f"Real Cost: {_cost_text(sig)}")
    lines.append(DISCLAIMER)
    return '\n'.join(lines)


def send_ntfy(title, message, priority=3, tags=()):
    server = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').strip().rstrip('/')
    payload = {
        'topic': os.environ['NTFY_TOPIC'],
        'title': title,
        'message': _cut(message),
        'priority': priority,
        'tags': list(tags),
    }
    req = urllib.request.Request(
        server + '/',
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={'Content-Type': 'application/json; charset=utf-8'},
    )
    urllib.request.urlopen(req, timeout=20).read()


def send_signal(sig, votes, whale_lines=()):
    bias = _forced_bias(sig)
    action = _action(sig)
    tag = 'chart_with_upwards_trend' if bias == 'BUY' else 'chart_with_downwards_trend'
    send_ntfy(f"{sig.get('symbol', '—')} | {bias} | {action}", build_card(sig, votes, whale_lines), 4, [tag, 'moneybag'])
    send_ntfy(f"گزارش کامل {sig.get('symbol', '—')}", build_report(sig, votes, whale_lines), 3, ['page_facing_up'])


if __name__ == '__main__':
    demo_sig = dict(
        symbol='XAUUSD',
        label='طلا',
        timeframe='30m',
        direction='HOLD',
        bias='BUY',
        action='WAIT',
        score=99,
        entry=3769.86,
        sl=3728.00,
        tps=[3820.00],
        reference_price=3769.86,
        price_target=3973.0,
        real_cost_toman=128000,
    )
    demo_votes = [
        dict(engine='Claude', model='claude-sonnet-5', direction='BUY', confidence=74, reason='Momentum مثبت است'),
        dict(engine='Grok', model='grok-4.6', direction='BUY', confidence=68, reason='News flow حمایتی'),
        dict(engine='Gemini', model='gemini-3-flash-preview', direction='SELL', confidence=55, reason='واگرایی کوتاه‌مدت'),
        dict(engine='OpenAI', model='gpt-5', error='timeout'),
    ]
    print(build_card(demo_sig, demo_votes))
    if '--send' in sys.argv:
        send_signal(demo_sig, demo_votes)
