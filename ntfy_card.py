#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pretty Persian ntfy cards: a short signal card plus a full per-engine report.

Demo without any model cost:  python ntfy_card.py --demo [--send]
"""
import json
import os
import sys
import urllib.request

FA = str.maketrans('0123456789.', '۰۱۲۳۴۵۶۷۸۹٫')
SEP = '━━━━━━━━━━━━━━━━━━'
ICON = {'Claude': '🟣', 'Grok': '⚫', 'Gemini': '🔵', 'OpenAI': '🟢'}
DIR = {'BUY': ('🟢', 'خرید · BUY', '📈'), 'SELL': ('🔴', 'فروش · SELL', '📉')}
DISCLAIMER = '⚠️ مدیریت ریسک را رعایت کنید؛ این یک تحلیل است و سود قطعی نیست.'


def fa(x):
    return str(x).translate(FA)


def rr(entry, sl, tp):
    risk = abs(entry - sl)
    return abs(tp - entry) / risk if risk else 0.0


def _cut(text, limit=3800):
    raw = text.encode('utf-8')
    return text if len(raw) <= limit else raw[:limit].decode('utf-8', 'ignore') + '\n…'


def _who(v):
    model = v.get('model')
    return f"{v['engine']} ({model})" if model else v['engine']


def build_card(sig, votes, whale_lines=()):
    d = sig['direction'].upper()
    dot, dname, trend = DIR.get(d, ('⚪', 'بدون معامله · HOLD', '➖'))
    lines = ['🚨🔥 سیگنال جدید TradingAgents 🔥🚨', SEP,
             f"💎 نماد: {sig['symbol']} ({sig['label']}) · ⏱ {sig['timeframe']}",
             f'{dot} نوع معامله: {dname} {trend}', SEP]
    if d in DIR:
        lines += [f"🎯 نقطهٔ ورود: {sig['entry']}", f"🛑 حد ضرر: {sig['sl']}"]
        for i, tp in enumerate(sig['tps'], 1):
            ratio = fa(round(rr(sig['entry'], sig['sl'], tp), 1))
            lines.append(f'✅ حد سود {fa(i)}: {tp}  (ریسک به ریوارد ۱ به {ratio})')
        lines.append(SEP)
    agree = sum(1 for v in votes if 'error' not in v and v['direction'].upper() == d)
    lines.append(f'🤖 رأی موتورها: {fa(agree)} از {fa(len(votes))} هم‌نظر')
    for v in votes:
        ic = ICON.get(v['engine'], '▫️')
        if 'error' in v:
            lines.append(f"{ic} {_who(v)}: ⛔ پاسخ نداد — {v['error']}")
        else:
            lines.append(f"{ic} {_who(v)}: {v['direction'].upper()}"
                         f" · اطمینان {fa(v.get('confidence', '؟'))}٪")
            if v.get('reason'):
                lines.append(f"   ↳ {v['reason']}")
    if whale_lines:
        lines += [SEP, *whale_lines]
    lines += [SEP, DISCLAIMER]
    return '\n'.join(lines)


def build_report(sig, votes, whale_lines=()):
    lines = [f"📋 گزارش کامل {sig['symbol']} · {sig['timeframe']}", SEP]
    for v in votes:
        ic = ICON.get(v['engine'], '▫️')
        lines.append(f'{ic} {_who(v)}')
        if 'error' in v:
            lines.append(f"⛔ {v['error']}")
        else:
            lines.append(f"جهت: {v['direction'].upper()} · اطمینان {fa(v.get('confidence', '؟'))}٪")
            lines.append((v.get('analysis') or v.get('reason') or '—')[:900])
        lines.append(SEP)
    if whale_lines:
        lines += [*whale_lines, SEP]
    lines.append(DISCLAIMER)
    return '\n'.join(lines)


def send_ntfy(title, message, priority=3, tags=()):
    server = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').strip().rstrip('/')
    payload = {'topic': os.environ['NTFY_TOPIC'], 'title': title,
               'message': _cut(message), 'priority': priority, 'tags': list(tags)}
    req = urllib.request.Request(server + '/', data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
                                 headers={'Content-Type': 'application/json; charset=utf-8'})
    urllib.request.urlopen(req, timeout=20).read()


def send_signal(sig, votes, whale_lines=()):
    d = sig['direction'].upper()
    tag = 'chart_with_downwards_trend' if d == 'SELL' else 'chart_with_upwards_trend'
    send_ntfy(f"{sig['symbol']} · {d}", build_card(sig, votes, whale_lines), 4, [tag])
    send_ntfy(f"گزارش کامل {sig['symbol']}", build_report(sig, votes, whale_lines), 3, ['page_facing_up'])


if __name__ == '__main__':
    # DEMO ONLY: trade numbers and engine votes are sample values to show the layout, not a real signal.
    # The whale block, when reachable, is REAL data for GOLD.
    demo_sig = dict(symbol='XAUUSD', label='طلا', timeframe='30m', direction='SELL',
                    entry=3667.21, sl=3709, tps=[3546.11])
    demo_votes = [dict(engine='Claude', model='claude-sonnet-5', direction='SELL', confidence=70,
                       reason='نمونهٔ آزمایشی'),
                  dict(engine='Gemini', error='نمونهٔ خطا')]
    try:
        from whale_agent import collect, render
        demo_whale = render(collect('GOLD'), demo_sig['direction'])
    except Exception as exc:
        demo_whale = [f'🐋 نهنگ‌ها: در دسترس نبود ({type(exc).__name__})']
    print(build_card(demo_sig, demo_votes, demo_whale))
    if '--send' in sys.argv:
        send_signal(demo_sig, demo_votes, demo_whale)
