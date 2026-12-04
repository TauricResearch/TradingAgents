#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Whale / crowd agent: contrarian to the retail crowd, aligned with big money.

Sources (public APIs only). A source that fails is reported as unavailable with the reason;
no number is ever invented.  Check from the CLI:  python whale_agent.py BTC

Changes after the first Actions run:
  * Binance futures answers HTTP 451 from GitHub runners -> retail crowd now tries OKX, then Bybit, then Binance.
  * BTC is not in the CFTC disaggregated dataset (empty result) -> it is read from the TFF dataset
    (leveraged funds). The TFF dataset id and field names are written from memory: if wrong, the source
    is shown as unavailable instead of guessing.
  * Top traders exist only on Binance; when blocked it is shown as unavailable.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

FA = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')
CFTC = 'https://publicreporting.cftc.gov/resource/'
# asset -> (dataset id, market code, long field, short field, who)
COT = {
    'GOLD': ('72hh-3qpy', '088691', 'm_money_positions_long', 'm_money_positions_short', 'صندوق‌ها'),
    'XAUT': ('72hh-3qpy', '088691', 'm_money_positions_long', 'm_money_positions_short', 'صندوق‌ها'),
    'BTC': ('gpe5-46if', '133741', 'lev_money_positions_long', 'lev_money_positions_short', 'صندوق‌های اهرمی'),
}
SYMBOL = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT', 'SOL': 'SOLUSDT', 'TRX': 'TRXUSDT',
          'XRP': 'XRPUSDT', 'GOLD': 'XAUUSDT', 'XAUT': 'XAUTUSDT'}
OKX_CCY = {'BTC', 'ETH', 'SOL', 'XRP', 'TRX'}


def fa(x):
    return str(x).translate(FA)


def fnum(n):
    return fa(f'{int(n):,}').replace(',', '٬')


def signed(n):
    return ('+' if n > 0 else '−' if n < 0 else '') + fa(abs(n))


def _get(url, params=None):
    if params:
        url += '?' + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={'User-Agent': 'tradingagents/1.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode('utf-8'))


def _why(exc):
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code in (403, 451):
            return f'بلاک برای IP گیت‌هاب (HTTP {exc.code})'
        return f'HTTP {exc.code}'
    return f'{type(exc).__name__}: {str(exc)[:50]}'


def _pick(row, base):
    for key in (base + '_all', base):
        if key in row:
            return int(float(row[key]))
    raise KeyError(base)


def cot(asset):
    cfg = COT.get(asset)
    if not cfg:
        return None
    dataset, code, long_f, short_f, who = cfg
    rows = _get(CFTC + dataset + '.json', {
        '$where': f"cftc_contract_market_code='{code}'",
        '$order': 'report_date_as_yyyy_mm_dd DESC', '$limit': 156})
    if not rows:
        raise RuntimeError('رکوردی برنگشت (کد یا دیتاست نادرست)')
    nets = [_pick(r, long_f) - _pick(r, short_f) for r in rows]
    lo, hi = min(nets), max(nets)
    pct = 100 * (nets[0] - lo) / (hi - lo) if hi > lo else 50
    score = 2 if pct >= 80 else 1 if pct >= 65 else -2 if pct <= 20 else -1 if pct <= 35 else 0
    trend = 'افزایشی' if len(nets) > 1 and nets[0] > nets[1] else 'کاهشی'
    date = rows[0]['report_date_as_yyyy_mm_dd'][:10]
    return score, (f'نت‌پوزیشن {who} {fnum(nets[0])} ({trend} نسبت به هفتهٔ قبل)، '
                   f'در صدک {fa(round(pct))} از ۳ سال اخیر · گزارش {fa(date)}')


# ---- retail crowd: first exchange that answers wins ----
def _okx_long_pct(asset):
    if asset not in OKX_CCY:
        return None
    d = _get('https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio',
             {'ccy': asset, 'period': '1H'})
    rows = d.get('data') or []
    if not rows:
        raise RuntimeError('پاسخ خالی')
    ratio = float(rows[0][1])  # long accounts / short accounts
    return 100 * ratio / (1 + ratio)


def _bybit_long_pct(asset):
    sym = SYMBOL.get(asset)
    if not sym:
        return None
    d = _get('https://api.bybit.com/v5/market/account-ratio',
             {'category': 'linear', 'symbol': sym, 'period': '1h', 'limit': 1})
    rows = (d.get('result') or {}).get('list') or []
    if not rows:
        raise RuntimeError('پاسخ خالی')
    return float(rows[0]['buyRatio']) * 100


def _binance_long_pct(asset):
    sym = SYMBOL.get(asset)
    if not sym:
        return None
    d = _get('https://fapi.binance.com/futures/data/globalLongShortAccountRatio',
             {'symbol': sym, 'period': '1h', 'limit': 1})
    return float(d[0]['longAccount']) * 100


def crowd_retail(asset):
    errors = []
    for name, fn in (('OKX', _okx_long_pct), ('Bybit', _bybit_long_pct), ('Binance', _binance_long_pct)):
        try:
            pct = fn(asset)
        except Exception as exc:
            errors.append(f'{name}: {_why(exc)}')
            continue
        if pct is None:
            continue
        score = -1 if pct >= 60 else 1 if pct <= 40 else 0
        side = 'فروش' if score < 0 else 'خرید' if score > 0 else 'خنثی'
        return score, f'{fa(round(pct))}٪ حساب‌ها لانگ‌اند · خلاف جمعیت: {side} (منبع: {name})'
    if errors:
        raise RuntimeError(' | '.join(errors))
    return None


def top_traders(asset):
    sym = SYMBOL.get(asset)
    if not sym:
        return None
    d = _get('https://fapi.binance.com/futures/data/topLongShortPositionRatio',
             {'symbol': sym, 'period': '1h', 'limit': 1})
    pct = float(d[0]['longAccount']) * 100
    score = 1 if pct >= 55 else -1 if pct <= 45 else 0
    return score, f'تاپ‌تریدرهای بایننس {fa(round(pct))}٪ لانگ'


SOURCES = [('COT (کالج فچر)', cot), ('جمعیت خرد', crowd_retail), ('تاپ‌تریدرها', top_traders)]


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
            items.append(dict(name=name, status='fail', text=f'در دسترس نبود — {_why(exc)}'))
    stance = 'BUY' if total >= 2 else 'SELL' if total <= -2 else 'NEUTRAL'
    return dict(score=total, stance=stance, items=items, grok=grok_note(asset))


def grok_note(asset):
    """Optional (TA_WHALE_GROK=1). Shown separately and labelled unverified; never part of the score."""
    if os.getenv('TA_WHALE_GROK') != '1':
        return None
    try:
        body = {'model': os.getenv('TA_GROK_MODEL') or 'grok-4.6', 'messages': [{'role': 'user', 'content':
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
    lines = [f"🐋 نهنگ‌ها و جمعیت — تمایل: {fa_stance} · امتیاز {signed(whale['score'])}"]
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
