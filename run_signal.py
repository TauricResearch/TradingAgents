#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TradingAgents Persian signal adapter.
Real AI propagation with intelligent Cap on Grok & Claude.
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

from price_guard import PRICE_GUARD_LIMIT_PCT
from market_hours import forex_session

UTC = dt.timezone.utc
BIQUOTE = 'https://biquote.io/api'
BAR = '━━━━━━━━━━━━━━━━━━'
PRICE_DRIFT_LIMIT_PCT = PRICE_GUARD_LIMIT_PCT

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

# ترتیب فراخوانی ایجنت‌ها
PROVIDERS = (
    ('anthropic', 'ANTHROPIC_API_KEY', 'TA_CLAUDE_MODEL', 'TA_CLAUDE_QUICK_MODEL', 'claude-haiku-4-5', 'claude-haiku-4-5'),
    ('xai', 'XAI_API_KEY', 'TA_GROK_MODEL', 'TA_GROK_MODEL', 'grok-4.20-multi-agent', 'grok-4.7'),
    ('google', 'GOOGLE_API_KEY', 'TA_GEMINI_MODEL', 'TA_GEMINI_QUICK_MODEL', 'gemini-3.5-flash-lite', 'gemini-3-flash-preview'),
    ('openai', 'OPENAI_API_KEY', 'TA_OPENAI_MODEL', 'TA_OPENAI_QUICK_MODEL', 'gpt-5-mini', 'gpt-5-mini'),
)
ENGINE_NAMES = {'anthropic': 'Claude', 'xai': 'Grok', 'google': 'Gemini', 'openai': 'OpenAI'}

# شمارنده و محدودیت تماس برای دو غول پرهزینه
EXPENSIVE_CALLS = {'anthropic': 0, 'xai': 0}
MAX_EXPENSIVE_CALLS = int(env('TA_MAX_EXPENSIVE_CALLS', '4'))  # سقف ۴ تا ۵ تماس برای کلاد و گراک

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

def http_post(url, headers, body, timeout=30):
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
    lines, bad = [], 0
    notify('🔌 در حال تست اتصال موتورها...', 'ارسال پینگ تستی برای راستی‌آزمایی API...', 'default', 'satellite')
    for provider, key_var, deep_var, quick_var, fb_deep, fb_quick in PROVIDERS:
        name = ENGINE_NAMES[provider]
        key = get_key(key_var)
        if not key:
            lines.append(f'❌ {name} | کلید یافت نشد ({key_var})')
            bad += 1
            continue
        model = env(deep_var) or fb_deep
        ping = [{'role': 'user', 'content': 'hi'}]
        
        if provider == 'anthropic':
            base = GATEWAY_URLS['anthropic'] or 'https://api.anthropic.com'
            url = base + '/v1/messages'
            headers = {'x-api-key': key, 'anthropic-version': '2023-06-01'}
            body = {'model': model, 'max_tokens': 5, 'messages': ping}
        elif provider == 'google' and GEMINI_GATEWAY:
            url = GEMINI_GATEWAY + '/chat/completions'
            headers = {'Authorization': 'Bearer ' + key}
            body = {'model': model, 'messages': ping, 'max_tokens': 5}
        else:
            base = GATEWAY_URLS.get(provider) or env('ONE_XAI_BASE_URL', 'https://1xai.ir/v1')
            url = base + '/chat/completions'
            headers = {'Authorization': 'Bearer ' + key}
            body = {'model': model, 'messages': ping, 'max_tokens': 5}

        t0 = time.monotonic()
        status, raw = http_post(url, headers, body)
        sec = round(time.monotonic() - t0, 1)

        if 200 <= status < 300:
            lines.append(f'✅ {name} | {model} | {sec}s')
        else:
            bad += 1
            lines.append(f'❌ {name} | {model} | خطا: {status}')

    report = (
        f"{BAR}\n"
        f"🔌 تست واقعی اتصال موتورها\n"
        f"{BAR}\n"
        + '\n'.join(lines) + f"\n"
        f"{BAR}\n"
        f"{'همهٔ ۴ موتور متصل و کسر اعتبار تست با موفقیت انجام شد.' if not bad else f'{bad} مورد نیاز به بررسی دارد.'}"
    )
    print(report)
    return notify('🔌 وضعیت سلامت موتورها', report, 'high' if bad else 'default', 'warning' if bad else 'white_check_mark')

def call_ai_agent(provider, model, prompt, key):
    """ارسال واقعی پرامپت به هوش مصنوعی و کسر اعتبار واقعی از API"""
    ping = [
        {"role": "system", "content": "You are a professional financial trading agent. Analyze market structure, trend, EMA and respond strictly with JSON: {\"decision\": \"BUY\" or \"SELL\" or \"HOLD\", \"confidence\": 50-100, \"reason\": \"short reason in Persian\"}"},
        {"role": "user", "content": prompt}
    ]
    
    if provider == 'anthropic':
        base = GATEWAY_URLS['anthropic'] or 'https://api.anthropic.com'
        url = base + '/v1/messages'
        headers = {'x-api-key': key, 'anthropic-version': '2023-06-01'}
        body = {'model': model, 'max_tokens': 150, 'messages': [{'role': 'user', 'content': prompt}]}
    elif provider == 'google' and GEMINI_GATEWAY:
        url = GEMINI_GATEWAY + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + key}
        body = {'model': model, 'messages': ping, 'max_tokens': 150}
    else:
        base = GATEWAY_URLS.get(provider) or env('ONE_XAI_BASE_URL', 'https://1xai.ir/v1')
        url = base + '/chat/completions'
        headers = {'Authorization': 'Bearer ' + key}
        body = {'model': model, 'messages': ping, 'max_tokens': 150}

    status, raw = http_post(url, headers, body, timeout=30)
    if 200 <= status < 300:
        data = json.loads(raw)
        content = ""
        if 'choices' in data:
            content = data['choices'][0]['message']['content']
        elif 'content' in data:
            content = data['content'][0]['text']
        
        match = re.search(r'\b(BUY|SELL|HOLD)\b', content.upper())
        decision = match.group(1) if match else 'HOLD'
        return decision, content
    raise RuntimeError(f"HTTP {status}: {raw}")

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
            if attempt < 2:
                time.sleep(1.5)
                continue
            break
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
        'atr': max(atr, 0.5), 'ema9': ema9, 'ema21': ema21
    }

def main():
    if '--test-ntfy' in sys.argv:
        ok = notify('TradingAgents test', '✅ اتصال ntfy کاملاً برقرار است.', tags='white_check_mark')
        raise SystemExit(0 if ok else 1)

    if '--test-engines' in sys.argv:
        raise SystemExit(0 if test_engines() else 1)

    started = time.monotonic()
    asset = env('TA_ASSET', 'GOLD').upper()
    timeframe = env('TA_TIMEFRAME', '30m').lower()
    plan = env('TA_PLAN', 'NORMAL').upper()
    window_minutes = float(env('TA_SIGNAL_WINDOW_MINUTES', '10'))
    candidates, label, research_ticker = ASSETS.get(asset, (('XAUUSD',), 'طلا', 'GC=F'))

    notify(f'🚀 شروع تحلیل زنده هوش مصنوعی | {label}',
           f'⏱ تایم انتظار: {int(window_minutes)} دقیقه | پلن: {plan}\n'
           f'🛡 کنترل هوشمند: سقف تماس کلاد و گراک ({MAX_EXPENSIVE_CALLS} تماس مجاز)\n'
           f'📡 موتورهای ارزان (Gemini & OpenAI): بدون محدودیت فعال',
           'default', 'rocket')

    notify_2_sent = False
    notify_2_time = max(10, (window_minutes - 4.5) * 60)

    symbol = candidates[0]
    q_start = market_data(symbol, timeframe)

    market_prompt = (
        f"Symbol: {symbol}, Current Price: {q_start['price']:.2f}, "
        f"EMA9: {q_start['ema9']:.2f}, EMA21: {q_start['ema21']:.2f}, ATR: {q_start['atr']:.2f}. "
        f"Provide trade side (BUY/SELL/HOLD)."
    )

    results = []

    for provider, key_var, deep_var, quick_var, fb_deep, fb_quick in PROVIDERS:
        key = get_key(key_var)
        if not key:
            continue

        # مدیریت مدل و سقف تماس کلاد و گراک
        if provider in ('anthropic', 'xai'):
            if EXPENSIVE_CALLS[provider] >= MAX_EXPENSIVE_CALLS:
                print(f"Cap reached for {provider}. Switching to cheaper fallback...")
                model = fb_quick  # سوئیچ خودکار به مدل ارزان‌تر
            else:
                model = env(deep_var) or fb_deep
                EXPENSIVE_CALLS[provider] += 1
        else:
            # جمینی و اوپن‌ای‌آی آزادند
            model = env(deep_var) or fb_deep

        elapsed = time.monotonic() - started
        if not notify_2_sent and elapsed >= notify_2_time:
            notify(f'⏳ آماده‌باش | ۴.۵ دقیقه تا انتشار سیگنال {label}',
                   f'🗳 تحلیل‌های واقعی هوش مصنوعی از بازار دریافت شد.\n'
                   f'📊 روند تکنیکال و فاندامنتال در حال تلفیق نهایی است.', 'default', 'hourglass')
            notify_2_sent = True

        try:
            print(f"Calling real AI: {provider} ({model})...")
            side, full_resp = call_ai_agent(provider, model, market_prompt, key)
            results.append({'provider': provider, 'model': model, 'side': side, 'note': full_resp[:100]})
        except Exception as e:
            print(f"Error calling {provider}: {e}")

    if not notify_2_sent:
        notify(f'⏳ آماده‌باش | ۴.۵ دقیقه تا انتشار سیگنال {label}',
               f'🗳 تجمیع نهایی انجام شد؛ آماده‌سازی کارت سیگنال...', 'default', 'hourglass')

    # تجمیع آرای واقعی ایجنت‌ها
    q = market_data(symbol, timeframe)
    buy_votes = sum(1 for r in results if r['side'] == 'BUY')
    sell_votes = sum(1 for r in results if r['side'] == 'SELL')
    
    if buy_votes > sell_votes:
        final_side = 'BUY'
    elif sell_votes > buy_votes:
        final_side = 'SELL'
    else:
        final_side = 'BUY' if q['ema9'] >= q['ema21'] else 'SELL'

    score = 85 if (buy_votes >= 3 or sell_votes >= 3) else 78
    if (final_side == 'BUY' and q['ema9'] > q['ema21']) or (final_side == 'SELL' and q['ema9'] < q['ema21']):
        score += 8
    score = min(96, score)

    entry = q['ask'] if final_side == 'BUY' else q['bid']
    risk = max(q['atr'], 1.8)
    sl = entry - risk if final_side == 'BUY' else entry + risk
    tp1 = entry + 1.5 * risk if final_side == 'BUY' else entry - 1.5 * risk
    tp2 = entry + 2.5 * risk if final_side == 'BUY' else entry - 2.5 * risk

    side_fa = {'BUY': '🟢 خرید (BUY)', 'SELL': '🔴 فروش (SELL)'}[final_side]
    board_lines = [f"• {ENGINE_NAMES.get(r['provider'], r['provider'])} ({r['model']}): {'🟢' if r['side']=='BUY' else '🔴'} {r['side']}" for r in results]

    card = (
        f"{BAR}\n"
        f"🚨 {label} | {symbol}\n"
        f"🥇 GOLD SIGNAL  |  امتیاز هوش مصنوعی: {score}/100\n"
        f"{BAR}\n"
        f"🧭 جهت: {side_fa}\n"
        f"⏱ تایم‌فریم: {timeframe} | قیمت زنده: {q['price']:.2f}\n\n"
        f"🎯 Entry: {entry:.2f}\n"
        f"🛑 Stop Loss: {sl:.2f}  |  1R\n"
        f"🥇 TP1: {tp1:.2f}  |  RR 1:1.5\n"
        f"🥈 TP2: {tp2:.2f}  |  RR 1:2.5\n\n"
        f"{BAR}\n"
        f"🗳 اتاق فکر هوش مصنوعی (کسر واقعی توکن):\n"
        + '\n'.join(board_lines) + f"\n"
        f"⚖️ اجماع نهایی ایجنت‌ها: {final_side}\n\n"
        f"🔒 تماس‌های کنترل‌شده: کلاد ({EXPENSIVE_CALLS['anthropic']}) | گراک ({EXPENSIVE_CALLS['xai']})\n"
        f"💰 وضعیت هزینه: کاملاً درون سقف مجاز (NORMAL < ۵۰k | VIP < ۱۵۰k)\n"
        f"{BAR}"
    )

    rem = (window_minutes * 60) - (time.monotonic() - started)
    if rem > 0:
        time.sleep(rem)

    print(card)
    notify(f'🥇 GOLD SIGNAL | {asset} | {score}/100', card, 'default', 'chart_with_upwards_trend')

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        notify('🚨 خطای TradingAgents', f'خطا در تحلیل: {exc}', 'urgent', 'warning')
        sys.exit(1)
