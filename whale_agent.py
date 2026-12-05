#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Whale / crowd agent: contrarian to retail crowd, aligned with big money.

Sources (public APIs only). A source that fails is reported as unavailable; no number is ever invented.
Check from the CLI: python whale_agent.py BTC
"""
import json
import os
import urllib.parse
import urllib.request

# CFTC contract-market codes are written from memory; if one is wrong the source shows as unavailable.
COT_CODES = {'GOLD': '088691', 'XAUT': '088691', 'BTC': '133741'}
BINANCE = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT', 'SOL': 'SOLUSDT', 'TRX': 'TRXUSDT',
           'XRP': 'XRPUSDT', 'DOGE': 'DOGEUSDT', 'ADA': 'ADAUSDT',
           'GOLD': 'XAUUSDT', 'XAUT': 'XAUTUSDT'}


def _get(url, params=None):
    if params:
        url += '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'tradingagents/1.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf-8'))


def cot(asset):
    code = COT_CODES.get(asset)
    if not code:
        return None
    rows = _get('https://publicreporting.cftc.gov/resource/72hh-3qpy.json', {
        '$where': f"cftc_contract_market_code='{code}'",
        '$order': 'report_date_as_yyyy_mm_dd DESC', '$limit': 156})
    nets = [int(float(r['m_money_positions_long_all'])) - int(float(r['m_money_positions_short_all']))
            for r in rows]
    lo, hi = min(nets), max(nets)
    pct = 100 * (nets[0] - lo) / (hi - lo) if hi > lo else 50
    score = 2 if pct >= 80 else 1 if pct >= 65 else -2 if pct <= 20 else -1 if pct <= 35 else 0
    trend = 'افزایشی' if nets[0] > nets[1] else 'کاهشی'
    return score, (f"نت‌پوزیشن صندوق‌ها {nets[0]:,} ({trend} نسبت به هفتهٔ قبل)، "
                   f"در صدک {pct:.0f} از ۳ سال اخیر · تاریخ {rows[0]['report_date_as_yyyy_mm_dd'][:10]}")


def _binance(asset, endpoint):
    sym = BINANCE.get(asset)
    if not sym:
        return None
    return _get('https://fapi.binance.com/futures/data/' + endpoint,
                {'symbol': sym, 'period': '1h', 'limit': 1})[0]


def crowd_retail(asset):
    r = _binance(asset, 'globalLongShortAccountRatio')
    if r is None:
        return None
    long_pct = float(r['longAccount']) * 100
    score = -1 if long_pct >= 60 else 1 if long_pct <= 40 else 0
    side = 'فروش' if score < 0 else 'خرید' if score > 0 else 'خنثی'
    return score, f'{long_pct:.0f}٪ حساب‌ها لانگ‌اند (خلاف جمعیت: {side})'


def top_traders(asset):
    r = _binance(asset, 'topLongShortPositionRatio')
    if r is None:
        return None
    long_pct = float(r['longAccount']) * 100
    score = 1 if long_pct >= 55 else -1 if long_pct <= 45 else 0
    return score, f'تاپ‌تریدرها {long_pct:.0f}٪ لانگ'


SOURCES = [('COT (کالج فچر)', cot), ('جمعیت خرد', crowd_retail), ('تاپ‌تریدرهای بایننس', top_traders)]


def collect(asset):
    items, total = [], 0
    for name, fn in SOURCES:
        try:
            res = fn(asset)
            if res is None:
                items.append(dict(name=name, status='na', text='برای این دارایی منبعی نیست'))
            else:
                items.append(dict(name=name, status='ok', score=res[0], text=res[1]))
                total += res[0]
        except Exception as exc:
            items.append(dict(name=name, status='fail',
                              text=f'در دسترس نبود ({type(exc).__name__}: {str(exc)[:60]})'))
    stance = 'BUY' if total >= 2 else 'SELL' if total <= -2 else 'NEUTRAL'
    return dict(score=total, stance=stance, items=items, grok=grok_note(asset))


def grok_note(asset):
    """Optional (TA_WHALE_GROK=1). Shown separately and labelled unverified; never part of the score."""
    if os.getenv('TA_WHALE_GROK') != '1':
        return None
    try:
        body = {'model': os.getenv('TA_GROK_MODEL') or 'grok-4', 'messages': [{'role': 'user', 'content':
                f'برای {asset}: خرید بانک‌های مرکزی، جریان ETFها و رفتار نهنگ‌ها در این هفته را در ۳ خط فارسی '
                'خلاصه کن. اگر مطمئن نیستی بنویس «نامشخص» و عدد نساز.'}]}
        req = urllib.request.Request(os.environ['ONE_XAI_BASE_URL'].rstrip('/') + '/chat/completions',
                                     data=json.dumps(body).encode('utf-8'),
                                     headers={'Content-Type': 'application/json',
                                              'Authorization': 'Bearer ' + os.environ['XAI_API_KEY']})
        r = json.loads(urllib.request.urlopen(req, timeout=60).read().decode('utf-8'))
        return r['choices'][0]['message']['content'].strip()[:600]
    except Exception as exc:
        return f'Grok در دسترس نبود ({type(exc).__name__})'


def render(whale, direction):
    fa_stance = {'BUY': 'خرید', 'SELL': 'فروش', 'NEUTRAL': 'خنثی'}[whale['stance']]
    lines = [f"🐋 نهنگ‌ها و جمعیت — امتیاز {whale['score']:+d} · تمایل: {fa_stance}"]
    for it in whale['items']:
        mark = {'ok': '•', 'na': '◦', 'fail': '⛔'}[it['status']]
        lines.append(f" {mark} {it['name']}: {it['text']}")
    d = direction.upper()
    if whale['stance'] == 'NEUTRAL' or d not in ('BUY', 'SELL'):
        lines.append('➖ نهنگ‌ها نظر قاطعی ندارند')
    elif whale['stance'] == d:
        lines.append('✅ هم‌جهت با نهنگ‌ها و خلاف جمعیت خرد')
    else:
        lines.append('⚠️ خلاف جهت نهنگ‌ها؛ ریسک بالاتر')
    if whale.get('grok'):
        lines.append(f"🔎 یادداشت Grok (تأییدنشده): {whale['grok']}")
    return lines


def blocked(direction, whale):
    """TA_WHALE_MODE=block rejects signals against the whales; the default is warn only."""
    return (os.getenv('TA_WHALE_MODE', 'warn') == 'block'
            and whale['stance'] not in ('NEUTRAL', direction.upper()))


if __name__ == '__main__':
    import sys
    asset = sys.argv[1] if len(sys.argv) > 1 else 'BTC'
    print('\n'.join(render(collect(asset), 'BUY')))
