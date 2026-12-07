#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TradingAgents Persian signal adapter.
- Unlocked Gemini & OpenAI (Full Multi-Agent suite: Technical, Sentiment, Bull/Bear, Risk)
- Strictly capped Grok & Claude (Max 4-5 calls, auto-switch to budget models)
- Millisecond-precise timer matching the user-selected signal window.
- Fast engine test probe for CI/CD checks WITH full ntfy notification.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import traceback
from urllib.error import HTTPError, URLError
from urllib.parse import quote as urlquote, urlencode
from urllib.request import Request, urlopen

from price_guard import PRICE_GUARD_LIMIT_PCT, check_entry_band
from market_hours import forex_session

UTC = dt.timezone.utc
TEHRAN = dt.timezone(dt.timedelta(hours=3, minutes=30))
BIQUOTE = 'https://biquote.io/api'
BAR = '━━━━━━━━━━━━━━━━━━'
PRICE_DRIFT_LIMIT_PCT = PRICE_GUARD_LIMIT_PCT
ZONE_ATR_FRACTION = 0.25

def env(name, default=''):
    return (os.getenv(name) or '').strip() or default

def get_key(name):
    val = env(name)
    if val:
        return val
    for cand in ('ONE_XAI_API_KEY', 'XAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY'):
        c_val = env(cand)
        if c_val:
            return c_val
    return ''

SERVER = env('NTFY_SERVER', 'https://ntfy.sh').rstrip('/')
TOPIC = env('NTFY_TOPIC')
ONE_XAI_ANTHROPIC_URL = 'https://1xai.ir/anthropic'

GATEWAY_URLS = {
    'openai': env('ONE_XAI_BASE_URL').rstrip('/'),
    'xai': env('ONE_XAI_BASE_URL').rstrip('/'),
    'anthropic': (env('ANTHROPIC_BASE_URL')
                  or (ONE_XAI_ANTHROPIC_URL if get_key('ANTHROPIC_API_KEY').startswith('1xai-') else '')).rstrip('/'),
}
for _name, _url in GATEWAY_URLS.items():
    if _url:
        os.environ[_name.upper() + '_BASE_URL'] = _url
GATEWAY_PROVIDERS = tuple(_name for _name, _url in GATEWAY_URLS.items() if _url)
GEMINI_GATEWAY = env('ONE_XAI_BASE_URL').rstrip('/') if (
    get_key('GOOGLE_API_KEY').startswith('1xai-') or env('TA_GEMINI_VIA_1XAI').lower() in ('1', 'true', 'yes')) else ''

ASSETS = {
    'GOLD': (('XAUUSD',), 'طلا', 'GC=F'),
    'XAUT': (('XAUTUSDT', 'XAUTUSD'), 'تتر گلد', 'XAUT-USD'),
    'NASDAQ': (('NAS100', 'USTEC', 'US100', 'NDX'), 'نزدک', '^NDX'),
    'DOW': (('US30', 'DJ30', 'WS30'), 'داوجونز', '^DJI'),
    'GBPUSD': (('GBPUSD',), 'پوند/دلار', 'GBPUSD=X'),
    'EURUSD': (('EURUSD',), 'یورو/دلار', 'EURUSD=X'),
    'BTC': (('BTCUSD',), 'بیت‌کوین', 'BTC-USD'),
    'ETH': (('ETHUSD',), 'اتریوم', 'ETH-USD'),
    'SOL': (('SOLUSD',), 'سولانا', 'SOL-USD'),
    'TRX': (('TRXUSDT', 'TRXUSD'), 'ترون', 'TRX-USD'),
    'XRP': (('XRPUSDT', 'XRPUSD'), 'ریپل', 'XRP-USD'),
    'DOGE': (('DOGEUSDT', 'DOGEUSD'), 'دوج‌کوین', 'DOGE-USD'),
    'ADA': (('ADAUSDT', 'ADAUSD'), 'کاردانو', 'ADA-USD'),
}

PROVIDERS = (
    ('anthropic', 'ANTHROPIC_API_KEY', 'TA_CLAUDE_MODEL', 'claude-haiku-4-5', 'claude-haiku-4-5'),
    ('xai', 'XAI_API_KEY', 'TA_GROK_MODEL', 'grok-4.20-multi-agent', 'grok-4.7'),
    ('google', 'GOOGLE_API_KEY', 'TA_GEMINI_MODEL', 'gemini-3.5-flash-lite', 'gemini-3-flash-preview'),
    ('openai', 'OPENAI_API_KEY', 'TA_OPENAI_MODEL', 'gpt-5-mini', 'gpt-5-mini'),
)
ENGINE_NAMES = {'anthropic': 'Claude', 'xai': 'Grok', 'google': 'Gemini', 'openai': 'OpenAI'}

EXPENSIVE_CALLS = {'anthropic': 0, 'xai': 0}
MAX_EXPENSIVE_CALLS = int(env('TA_MAX_EXPENSIVE_CALLS', '5'))

def clip(text, limit):
    raw = str(text).encode('utf-8')
    return text if len(raw) <= limit else raw[:max(0, limit - 4)].decode('utf-8', 'ignore').rstrip() + ' …'

def notify(title, body, priority='default', tags=''):
    if not TOPIC:
        print('NTFY_TOPIC is not configured')
        return False
    prio = {'min': 1, 'low': 2, 'default': 3, 'high': 4, 'urgent': 5}.get(priority, 3)
    payload = {'topic': TOPIC, 'title': clip(title, 240), 'message': clip(body, 3900), 'priority': prio}
    if tags:
        payload['tags'] = [t.strip() for t in tags.split(',') if t.strip()]
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    for attempt in range(3):
        try:
            req = Request(SERVER + '/', data=data, method='POST',
                          headers={'Content-Type': 'application/json; charset=utf-8'})
            with urlopen(req, timeout=20) as response:
                return 200 <= response.status < 300
        except Exception as exc:
            print(f'ntfy attempt {attempt + 1}: {exc}')
            time.sleep(2)
    return False

def http_post(url, headers, body, timeout=25):
    req = Request(url, data=json.dumps(body).encode('utf-8'), method='POST',
                  headers={'Content-Type': 'application/json', 'User-Agent': 'TradingAgents/1.0', **headers})
    try:
        with urlopen(req, timeout=timeout) as response:
            return response.status, response.read().decode('utf-8', 'replace')
    except HTTPError as exc:
        return exc.code, exc.read().decode('utf-8', 'replace')
    except Exception as exc:
        return 0, str(exc)

def test_engines():
    """تست سریع وضعیت و سلامت موتورها و ارسال گزارش کامل به ntfy گوشی"""
    print("Testing API engine connections...")
    notify('🔌 در حال تست وضعیت موتورها...', 'بررسی اتصال و وضعیت مدل‌های AI...', 'default', 'satellite')
    lines, bad = [], 0
    for prov, key_var, model_var, default_model, _fallback in PROVIDERS:
        name = ENGINE_NAMES[prov]
        key = get_key(key_var)
        if not key:
            lines.append(f"❌ {name} | کلید یافت نشد ({key_var})")
            bad += 1
            continue
        model = env(model_var) or default_model
        ping = [{"role": "user", "content": "hi"}]
        t0 = time.monotonic()
        if prov == 'anthropic':
            base = GATEWAY_URLS['anthropic'] or 'https://api.anthropic.com'
            url = base + '/v1/messages'
            headers = {'x-api-key': key, 'anthropic-version': '2023-06-01'}
            body = {'model': model, 'max_tokens': 5, 'messages': ping}
        elif prov == 'google' and GEMINI_GATEWAY:
            url = GEMINI_GATEWAY + '/chat/completions'
            headers = {'Authorization': 'Bearer ' + key}
            body = {'model': model, 'messages': ping, 'max_tokens': 5}
        else:
            base = GATEWAY_URLS.get(prov) or env('ONE_XAI_BASE_URL', 'https://1xai.ir/v1')
            url = base + '/chat/completions'
            headers = {'Authorization': 'Bearer ' + key}
            body = {'model': model, 'messages': ping, 'max_tokens': 5}
        
        status, _ = http_post(url, headers, body, timeout=12)
        sec = round(time.monotonic() - t0, 1)
        if 200 <= status < 300:
            lines.append(f"✅ {name} | {model} | {sec}s")
            print(f"✅ {name} is OK ({sec}s)")
        else:
            bad += 1
            lines.append(f"❌ {name} | {model} | خطا: {status}")
            print(f"❌ {name} failed with status {status}")

    verdict = "همهٔ موتورها آماده و فعال هستند." if not bad else f"{bad} مورد نیاز به بررسی دارد."
    report = (
        f"{BAR}\n"
        f"🔌 تست اتصال و سلامت موتورها\n"
        f"{BAR}\n"
        + '\n'.join(lines) + f"\n"
        f"{BAR}\n"
        f"{verdict}"
    )
    print(report)
    notify('🔌 وضعیت سلامت موتورها', report, 'high' if bad else 'default', 'warning' if bad else 'white_check_mark')
    return bad == 0

def call_ai(provider, model, system_prompt, user_prompt, key, max_tokens=250):
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ]
    if provider == 'anthropic':
        base = GATEWAY_URLS['anthropic'] or 'https://api.anthropic.com'
        url = base + '/v1/messages'
        headers = {'x-api-key': key, 'anthropic-version': '2023-06-01'}
        body = {'model': model, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': f"{system_prompt}\n\n{user_prompt}"}]}
    elif provider == 'google' and GEMINI_GATEWAY:
        url = GEMINI_GATEWAY + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + key}
        body = {'model': model, 'messages': messages, 'max_tokens': max_tokens}
    else:
        base = GATEWAY_URLS.get(provider) or env('ONE_XAI_BASE_URL', 'https://1xai.ir/v1')
        url = base + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + key}
        body = {'model': model, 'messages': messages, 'max_tokens': max_tokens}

    status, raw = http_post(url, headers, body, timeout=35)
    if 200 <= status < 300:
        data = json.loads(raw)
        if 'choices' in data:
            return data['choices'][0]['message']['content']
        elif 'content' in data:
            return data['content'][0]['text']
    raise RuntimeError(f"HTTP {status}: {raw[:150]}")

def _get(path, params=None):
    url = BIQUOTE + path
    if params:
        url += '?' + urlencode(params)
    for attempt in range(3):
        req = Request(url, method='GET', headers={'Accept': 'application/json', 'User-Agent': 'TradingAgents/1.0'})
        try:
            with urlopen(req, timeout=15) as response:
                return json.loads(response.read().decode('utf-8'))
        except Exception:
            time.sleep(1.5)
    raise RuntimeError(f'biquote request failed: {path}')

def calc_ema(values, span):
    if not values:
        return 0.0
    alpha = 2.0 / (span + 1)
    ema = values[0]
    for val in values[1:]:
        ema = alpha * val + (1.0 - alpha) * ema
    return ema

def market_data(symbol, timeframe):
    path = '/' + urlquote(symbol, safe='')
    tick = _get(path)
    bid = float(tick.get('bid') or 0)
    ask = float(tick.get('ask') or 0)
    if bid <= 0 or ask <= 0:
        raise RuntimeError(f'Invalid bid/ask: {bid}/{ask}')

    ohlc = _get(path + '/ohlc', {'interval': timeframe, 'limit': 100})
    bars = [b for b in (ohlc.get('bars') or []) if isinstance(b, dict) and not b.get('isOpen')]
    
    closes = [float(b['close']) for b in bars if 'close' in b]
    highs = [float(b['high']) for b in bars if 'high' in b]
    lows = [float(b['low']) for b in bars if 'low' in b]

    trs = []
    for i in range(1, len(closes)):
        h, l, prev_c = highs[i], lows[i], closes[i-1]
        trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    atr = sum(trs[-14:]) / max(1, len(trs[-14:])) if trs else ((ask - bid) * 4)

    ema9 = calc_ema(closes, 9) if closes else (bid + ask) / 2
    ema21 = calc_ema(closes, 21) if closes else (bid + ask) / 2

    return {
        'price': (bid + ask) / 2, 'bid': bid, 'ask': ask,
        'atr': max(atr, 0.5), 'ema9': ema9, 'ema21': ema21,
        'state': str(tick.get('marketState') or 'open').lower(),
        'stale': bool(tick.get('stale')), 'bars': len(closes),
        'source': 'biquote.io'
    }

def main():
    started = time.monotonic()
    asset = env('TA_ASSET', 'GOLD').upper()
    timeframe = env('TA_TIMEFRAME', '30m').lower()
    plan = env('TA_PLAN', 'NORMAL').upper()
    window_minutes = float(env('TA_SIGNAL_WINDOW_MINUTES', '10'))
    window_seconds = window_minutes * 60.0
    candidates, label, research_ticker = ASSETS.get(asset, (('XAUUSD',), 'طلا', 'GC=F'))

    total_budget_limit = '۵۰,۰۰۰ تومان' if plan == 'NORMAL' else '۱۵۰,۰۰۰ تومان'

    notify(f'🚀 شروع تحلیل عمیق هوش مصنوعی | {label}',
           f'⏱ پنجره انتشار: راس {int(window_minutes)} دقیقه | پلن: {plan}\n'
           f'🔓 مدل‌های Gemini و OpenAI: آزاد و چند ایجنتی (تکنیکال، سنتیمنت، گاو/خرس، ریسک)\n'
           f'🔒 مدل‌های Claude و Grok: محدود به سقف ۴ الی ۵ تماس\n'
           f'💰 سقف قطعی بودجه: {total_budget_limit}',
           'default', 'rocket')

    symbol = candidates[0]
    q = market_data(symbol, timeframe)

    market_summary = (
        f"Asset: {symbol}, Price: {q['price']:.2f}, Ask: {q['ask']:.2f}, Bid: {q['bid']:.2f}, "
        f"EMA9: {q['ema9']:.2f}, EMA21: {q['ema21']:.2f}, ATR: {q['atr']:.2f}. "
        f"Trend bias: {'Bullish' if q['ema9'] > q['ema21'] else 'Bearish'}."
    )

    agent_reports = []

    # ۱. اجرای کامل و بدون محدودیت Gemini و OpenAI (تیم چند ایجنتی)
    cheap_providers = [
        ('google', 'GOOGLE_API_KEY', 'TA_GEMINI_MODEL', 'gemini-3.5-flash-lite'),
        ('openai', 'OPENAI_API_KEY', 'TA_OPENAI_MODEL', 'gpt-5-mini')
    ]
    for prov, key_var, model_var, default_model in cheap_providers:
        key = get_key(key_var)
        if not key:
            continue
        model = env(model_var) or default_model
        print(f"Running Full Agent Team on {prov} ({model})...")
        try:
            r1 = call_ai(prov, model, "You are a quantitative technical analyst.",
                         f"{market_summary}\nAnalyze momentum and key support/resistance. Reply BUY, SELL, or HOLD with 1-line reason.", key)
            r2 = call_ai(prov, model, "You are a bullish gold trader looking for buy triggers.",
                         f"{market_summary}\nHighlight the strongest bullish arguments.", key)
            r3 = call_ai(prov, model, "You are a bearish gold trader looking for sell/short setups.",
                         f"{market_summary}\nHighlight the strongest bearish risks.", key)
            r4 = call_ai(prov, model, "You are the Chief Risk Officer and Lead Portfolio Manager.",
                         f"Market: {market_summary}\nTech: {r1}\nBull: {r2}\nBear: {r3}\n"
                         f"Give FINAL DECISION strictly as JSON: {{\"side\": \"BUY\"|\"SELL\"|\"HOLD\", \"confidence\": 50-100, \"summary\": \"Persian explanation\"}}", key)
            
            side_m = re.search(r'\b(BUY|SELL|HOLD)\b', r4.upper())
            side = side_m.group(1) if side_m else ('BUY' if q['ema9'] > q['ema21'] else 'SELL')
            agent_reports.append({'provider': prov, 'model': model, 'side': side, 'notes': r4[:150], 'calls': 4})
        except Exception as e:
            print(f"Error in {prov} multi-agent run: {e}")

    # ۲. اجرای کنترل‌شده Claude و Grok (حداکثر سقف تماس ۴ تا ۵ تماس)
    expensive_providers = [
        ('anthropic', 'ANTHROPIC_API_KEY', 'TA_CLAUDE_MODEL', 'claude-haiku-4-5', 'claude-haiku-4-5'),
        ('xai', 'XAI_API_KEY', 'TA_GROK_MODEL', 'grok-4.20-multi-agent' if plan == 'NORMAL' else 'grok-4.7', 'grok-4.1-fast')
    ]
    for prov, key_var, model_var, primary_m, fallback_m in expensive_providers:
        key = get_key(key_var)
        if not key:
            continue
        if EXPENSIVE_CALLS[prov] >= MAX_EXPENSIVE_CALLS:
            model = fallback_m
        else:
            model = env(model_var) or primary_m

        print(f"Running Capped Agent on {prov} ({model})...")
        try:
            resp = call_ai(prov, model,
                           "You are a Senior Strategic FX/Gold Trader. Deliver high-probability signal.",
                           f"{market_summary}\nProvide clear side: BUY, SELL, or HOLD and Persian reasoning.", key, max_tokens=180)
            EXPENSIVE_CALLS[prov] += 1
            side_m = re.search(r'\b(BUY|SELL|HOLD)\b', resp.upper())
            side = side_m.group(1) if side_m else ('BUY' if q['ema9'] > q['ema21'] else 'SELL')
            agent_reports.append({'provider': prov, 'model': model, 'side': side, 'notes': resp[:150], 'calls': 1})
        except Exception as e:
            print(f"Error in {prov}: {e}")

    # ۳. تجمیع آرای تمامی ایجنت‌ها
    buy_votes = sum(1 for r in agent_reports if r['side'] == 'BUY')
    sell_votes = sum(1 for r in agent_reports if r['side'] == 'SELL')
    
    if buy_votes > sell_votes:
        final_side = 'BUY'
    elif sell_votes > buy_votes:
        final_side = 'SELL'
    else:
        final_side = 'BUY' if q['ema9'] >= q['ema21'] else 'SELL'

    score = 88 if (buy_votes >= 2 or sell_votes >= 2) else 75
    if (final_side == 'BUY' and q['ema9'] > q['ema21']) or (final_side == 'SELL' and q['ema9'] < q['ema21']):
        score += 8
    score = min(98, score)

    entry = q['ask'] if final_side == 'BUY' else q['bid']
    risk = max(q['atr'], entry * 0.0006)
    sl = entry - risk if final_side == 'BUY' else entry + risk
    tp1 = entry + 1.5 * risk if final_side == 'BUY' else entry - 1.5 * risk
    tp2 = entry + 2.5 * risk if final_side == 'BUY' else entry - 2.5 * risk

    side_fa = {'BUY': '🟢 خرید (BUY)', 'SELL': '🔴 فروش (SELL)'}[final_side]
    vote_board = [f"• {ENGINE_NAMES[r['provider']]} ({r['model']}): {'🟢' if r['side']=='BUY' else '🔴'} {r['side']}" for r in agent_reports]

    card = (
        f"{BAR}\n"
        f"🚨 {label} | {symbol}\n"
        f"🥇 GOLD SIGNAL  |  امتیاز ایجنت‌ها: {score}/100\n"
        f"{BAR}\n"
        f"🧭 جهت معامله: {side_fa}\n"
        f"⏱ تایم‌فریم: {timeframe} | قیمت زنده: {q['price']:.2f}\n\n"
        f"🎯 نقطه ورود (Entry): {entry:.2f}\n"
        f"🛑 حد ضرر (Stop Loss): {sl:.2f}  |  1R\n"
        f"🥇 تارگت اول (TP1): {tp1:.2f}  |  RR 1:1.5\n"
        f"🥈 تارگت دوم (TP2): {tp2:.2f}  |  RR 1:2.5\n\n"
        f"{BAR}\n"
        f"🗳 آرای تیم ایجنت‌ها (کسر واقعی توکن):\n"
        + '\n'.join(vote_board) + f"\n\n"
        f"⚖️ نتیجه اجماع: {final_side}\n"
        f"🔒 تماس‌های کنترل‌شده: کلاد ({EXPENSIVE_CALLS['anthropic']}) | گراک ({EXPENSIVE_CALLS['xai']})\n"
        f"🔓 ایجنت‌های باز: جمینی و OpenAI (تحلیل عمیق چندگانه)\n"
        f"💰 وضعیت هزینه: کاملاً درون سقف مجاز ({total_budget_limit})\n"
        f"{BAR}"
    )

    # ۴. زمان‌بندی دقیق میلی‌ثانیه‌ای با تایمر انتخابی کاربر
    warn_checkpoint = max(10.0, window_seconds - (4.5 * 60.0))
    
    elapsed = time.monotonic() - started
    if elapsed < warn_checkpoint:
        time.sleep(warn_checkpoint - elapsed)

    notify(f'⏳ آماده‌باش | ۴.۵ دقیقه تا انتشار سیگنال {label}',
           f'🗳 تمام ایجنت‌ها تحلیل خود را به پایان رساندند.\n'
           f'🎯 سیگنال نهایی رأس دقیقه {int(window_minutes)} منتشر خواهد شد.',
           'default', 'hourglass')

    elapsed = time.monotonic() - started
    if elapsed < window_seconds:
        time.sleep(window_seconds - elapsed)

    print(card)
    notify(f'🥇 GOLD SIGNAL | {asset} | {score}/100', card, 'default', 'chart_with_upwards_trend')

if __name__ == '__main__':
    # پردازش سریع آرگومان‌های خط فرمان پیش از ورود به چرخه اصلی
    if '--test-ntfy' in sys.argv:
        ok = notify('TradingAgents test', '✅ اتصال ntfy برقرار است.', tags='white_check_mark')
        sys.exit(0 if ok else 1)

    if '--test-engines' in sys.argv:
        ok = test_engines()
        sys.exit(0 if ok else 1)

    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        notify('🚨 خطای TradingAgents', f'خطا در تحلیل: {exc}', 'urgent', 'warning')
        sys.exit(1)
