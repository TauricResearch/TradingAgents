#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TradingAgents Persian signal adapter. Research/alerts only; never places orders.

Price source: biquote.io public REST API (no key, no account).
  quote: GET /api/{symbol}        bars: GET /api/{symbol}/ohlc
No broker login and no access to any trading terminal.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.parse import quote as urlquote, urlencode
from urllib.request import Request, urlopen

from price_guard import PRICE_GUARD_LIMIT_PCT, check_entry_band
from market_hours import forex_session

UTC = dt.timezone.utc
TEHRAN = dt.timezone(dt.timedelta(hours=3, minutes=30))  # Iran has no DST since 2022
BIQUOTE = 'https://biquote.io/api'
BAR = '━━━━━━━━━━━━━━━━━━'
PRICE_DRIFT_LIMIT_PCT = PRICE_GUARD_LIMIT_PCT  # warn and guard the entry when price moved this much (0.5%)
ZONE_ATR_FRACTION = 0.25  # entry zone half-width = 0.25 x ATR around the live mid price

def env(name, default=''):
    """GitHub passes '' for unset vars/secrets; treat blank as missing."""
    value = (os.getenv(name) or '').strip()
    return value or default

SERVER = env('NTFY_SERVER', 'https://ntfy.sh').rstrip('/')
TOPIC = env('NTFY_TOPIC')
ONE_XAI_ANTHROPIC_URL = 'https://1xai.ir/anthropic'
GATEWAY_URLS = {
    'openai': env('ONE_XAI_BASE_URL').rstrip('/'),
    'xai': env('ONE_XAI_BASE_URL').rstrip('/'),
    'anthropic': (env('ANTHROPIC_BASE_URL')
                  or (ONE_XAI_ANTHROPIC_URL if env('ANTHROPIC_API_KEY').startswith('1xai-') else '')).rstrip('/'),
}
for _name, _url in GATEWAY_URLS.items():
    if _url:
        os.environ[_name.upper() + '_BASE_URL'] = _url
GATEWAY_PROVIDERS = tuple(_name for _name, _url in GATEWAY_URLS.items() if _url)
GEMINI_GATEWAY = env('ONE_XAI_BASE_URL').rstrip('/') if (
    env('GOOGLE_API_KEY').startswith('1xai-') or env('TA_GEMINI_VIA_1XAI').lower() in ('1', 'true', 'yes')) else ''
LIST_PROBE_LIMIT = 12

WEEKLY_SESSION_ASSETS = {'GOLD', 'GBPUSD', 'EURUSD'}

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

TIMEFRAMES = {'1m': 1, '5m': 5, '15m': 15, '30m': 30, '60m': 60, '4h': 240, '1d': 1440}
INTERVALS = {'1m': '1m', '5m': '5m', '15m': '15m', '30m': '30m', '60m': '1h', '4h': '4h', '1d': '1d'}
MIN_BARS = 30

PROVIDERS = (
    ('anthropic', 'ANTHROPIC_API_KEY', 'TA_CLAUDE_MODEL', 'TA_CLAUDE_QUICK_MODEL', 'claude-sonnet-5', 'claude-haiku-4-5'),
    ('xai', 'XAI_API_KEY', 'TA_GROK_MODEL', 'TA_GROK_MODEL', 'grok-4', 'grok-4'),
    ('google', 'GOOGLE_API_KEY', 'TA_GEMINI_MODEL', 'TA_GEMINI_QUICK_MODEL', 'gemini-2.5-pro', 'gemini-2.5-flash'),
    ('openai', 'OPENAI_API_KEY', 'TA_OPENAI_MODEL', 'TA_OPENAI_QUICK_MODEL', 'gpt-5', 'gpt-5-mini'),
)
RATINGS = {'BUY': 'BUY', 'OVERWEIGHT': 'BUY', 'SELL': 'SELL', 'UNDERWEIGHT': 'SELL', 'HOLD': 'HOLD'}
ENGINE_NAMES = {'anthropic': 'Claude', 'xai': 'Grok', 'google': 'Gemini', 'openai': 'OpenAI'}
OPENAI_DEFAULT_BASES = {'openai': 'https://api.openai.com/v1', 'xai': 'https://api.x.ai/v1'}
OPENAI_ENV_LOCK = threading.Lock()

def clip(text, limit):
    text = str(text)
    raw = text.encode('utf-8')
    if len(raw) <= limit:
        return text
    return raw[:max(0, limit - 4)].decode('utf-8', 'ignore').rstrip() + ' …'

def redact(text):
    text = str(text)
    for name in ('ANTHROPIC_API_KEY', 'XAI_API_KEY', 'GOOGLE_API_KEY', 'OPENAI_API_KEY',
                 'FRED_API_KEY', 'NTFY_TOPIC'):
        value = env(name)
        if len(value) >= 6:
            text = text.replace(value, '***')
    return re.sub(r'\b(?:sk|xai|1xai)[-_][-_A-Za-z0-9]{8,}|AIza[-_A-Za-z0-9]{20,}', '***', text)

def safe_reason(exc):
    return clip(redact(' '.join(f'{type(exc).__name__}: {exc}'.split())), 300)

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

def calculate_cost_toman(plan, engine_count):
    # محاسبه بر اساس توکن‌های میانگین ۵۰ تا ۷۰ هزار توکن در هر دور اجرای ۴ ایجنت
    if str(plan).upper() == 'VIP':
        cost = engine_count * 950  # مدل‌های Grok 4.7, Gemini 3.8 Flash, Haiku
        return f"{cost:,} تومان (پلن VIP)"
    else:
        cost = engine_count * 250  # مدل‌های Flash-Lite و Mini
        return f"{cost:,} تومان (پلن NORMAL)"

class SymbolNotFound(RuntimeError):
    pass

def _get(path, params=None):
    url = BIQUOTE + path
    if params:
        url += '?' + urlencode(params)
    last = 'no attempt'
    for attempt in range(3):
        req = Request(url, method='GET', headers={'Accept': 'application/json',
                                                  'User-Agent': 'TradingAgents-Signal/1.0'})
        try:
            with urlopen(req, timeout=20) as response:
                return json.loads(response.read().decode('utf-8'))
        except HTTPError as exc:
            if exc.code == 404:
                raise SymbolNotFound(path) from exc
            last = f'HTTP {exc.code}'
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                wait = str((exc.headers.get('Retry-After') if exc.headers else '') or '')
                time.sleep(min(int(wait), 60) if wait.isdigit() else 5)
                continue
            break
        except (URLError, TimeoutError, ValueError) as exc:
            last = f'{type(exc).__name__}: {exc}'
            if attempt < 2:
                time.sleep(3)
                continue
            break
    raise RuntimeError(f'biquote request failed ({path}): {last}')

def parse_stamp(raw):
    if not raw:
        return None
    try:
        text = re.sub(r'(\.\d{6})\d+', r'\1', str(raw).strip()).replace('Z', '+00:00')
        stamp = dt.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    return stamp.astimezone(UTC)

def market_data(symbol, timeframe):
    import pandas as pd

    path = '/' + urlquote(symbol, safe='')
    tick = _get(path)
    if not isinstance(tick, dict):
        raise RuntimeError(f'Unexpected quote payload for {symbol}')
    try:
        bid = float(tick.get('bid') or 0)
        ask = float(tick.get('ask') or 0)
    except (TypeError, ValueError):
        bid = ask = 0.0
    if bid <= 0 or ask <= 0 or ask < bid:
        raise RuntimeError(f'Invalid bid/ask for {symbol}: bid={bid} ask={ask}')

    now = dt.datetime.now(UTC)
    stamp = parse_stamp(tick.get('timestamp') or tick.get('lastQuoteAt'))
    try:
        age = max(0.0, float(tick['quoteAgeSeconds']))
    except (KeyError, TypeError, ValueError):
        if stamp is None:
            raise RuntimeError(f'Quote for {symbol} has no usable timestamp')
        age = max(0.0, (now - stamp).total_seconds())
    if stamp is None:
        stamp = now - dt.timedelta(seconds=age)

    ohlc = _get(path + '/ohlc', {'interval': INTERVALS[timeframe], 'limit': 200})
    rows = ohlc.get('bars') if isinstance(ohlc, dict) else None
    closed = [b for b in (rows or []) if isinstance(b, dict) and not b.get('isOpen')]
    frame = pd.DataFrame(closed)
    columns = ('openTime', 'open', 'high', 'low', 'close')
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise RuntimeError(f'OHLC payload for {symbol} lacks {missing} ({len(closed)} closed bars)')
    frame['openTime'] = pd.to_datetime(frame['openTime'], utc=True, errors='coerce')
    for col in columns[1:]:
        frame[col] = pd.to_numeric(frame[col], errors='coerce')
    frame = (frame.dropna(subset=list(columns)).drop_duplicates('openTime')
             .sort_values('openTime').reset_index(drop=True))
    if len(frame) < MIN_BARS:
        raise RuntimeError(f'Only {len(frame)} closed {timeframe} bars for {symbol}; need {MIN_BARS}')

    close, high, low = frame['close'], frame['high'], frame['low']
    prev = close.shift(1)
    tr = pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    if not atr > 0:
        raise RuntimeError(f'Invalid ATR for {symbol}')
    last_bar_end = (frame['openTime'].iloc[-1].to_pydatetime()
                    + dt.timedelta(minutes=TIMEFRAMES[timeframe]))

    return {
        'price': (bid + ask) / 2, 'bid': bid, 'ask': ask, 'stamp': stamp, 'age': age,
        'state': str(tick.get('marketState') or 'unknown').lower(),
        'stale': bool(tick.get('stale')),
        'bar_lag': max(0.0, (stamp - last_bar_end).total_seconds()),
        'atr': atr,
        'ema9': float(close.ewm(span=9, adjust=False).mean().iloc[-1]),
        'ema21': float(close.ewm(span=21, adjust=False).mean().iloc[-1]),
        'bars': len(frame),
        'source': 'biquote.io / ' + str(tick.get('source') or 'feed'),
    }

def first_quote(candidates, timeframe):
    for symbol in candidates:
        try:
            return symbol, market_data(symbol, timeframe)
        except SymbolNotFound:
            print(f'biquote has no symbol {symbol}')
    raise RuntimeError('Price feed has none of these symbols: ' + ', '.join(candidates))

def catalog_model(provider, mode):
    try:
        from tradingagents.llm_clients.model_catalog import MODEL_OPTIONS
        for item in MODEL_OPTIONS[provider][mode]:
            value = item[1] if isinstance(item, (tuple, list)) and len(item) > 1 else item
            if isinstance(value, str) and value.strip() and value.strip().lower() != 'custom':
                return value.strip()
    except Exception:
        pass
    return ''

def resolve_models(default_config):
    resolved = []
    for provider, key_var, deep_var, quick_var, fb_deep, fb_quick in PROVIDERS:
        if not env(key_var):
            continue
        native = default_config.get('llm_provider') == provider
        deep = (env(deep_var) or (default_config.get('deep_think_llm') if native else '')
                or catalog_model(provider, 'deep') or fb_deep)
        quick = (env(quick_var) or (default_config.get('quick_think_llm') if native else '')
                 or catalog_model(provider, 'quick') or fb_quick)
        print(f'provider {provider}: deep={deep} quick={quick}')
        resolved.append((provider, deep, quick))
    return resolved

def side_from_decision(decision, text):
    rating = str(decision or '').strip().upper()
    if len(rating) <= 40:
        found = set(re.findall(r'\b(BUY|OVERWEIGHT|SELL|UNDERWEIGHT|HOLD)\b', rating))
        if len(found) == 1:
            return RATINGS[found.pop()], True
    labelled = re.findall(
        r'(?:RATING|FINAL TRANSACTION PROPOSAL|FINAL DECISION|RECOMMENDATION)\W{0,15}'
        r'(BUY|OVERWEIGHT|SELL|UNDERWEIGHT|HOLD)\b', str(text or '').upper())
    if labelled:
        return RATINGS[labelled[-1]], True
    return 'HOLD', False

def extract_one_line_summary(text):
    """استخراج خلاصه یک‌خطی بسیار دقیق برای میزگرد هر ایجنت"""
    lines = str(text or '').splitlines()
    for l in lines:
        cleaned = l.strip().lstrip('-*•0123456789.)( ').strip()
        cleaned = re.sub(r'\*\*', '', cleaned)
        if len(cleaned) > 25 and not cleaned.startswith(('#', '|', '=', '-', '━')):
            return clip(cleaned, 120)
    return 'تأیید ساختار روند و نقدینگی بازار'

def main():
    started = time.monotonic()
    asset = env('TA_ASSET', 'GOLD').upper()
    timeframe = env('TA_TIMEFRAME', '30m').lower()
    plan = env('TA_PLAN', 'VIP').upper()

    candidates, label, research_ticker = ASSETS[asset]
    tf_seconds = TIMEFRAMES[timeframe] * 60

    if not any(env(row[1]) for row in PROVIDERS):
        raise RuntimeError('No model API key configured')

    symbol, start_quote = first_quote(candidates, timeframe)
    price_at_start = start_quote['price']

    # Upstream TradingAgents
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    providers = resolve_models(DEFAULT_CONFIG)
    today = dt.datetime.now(UTC).date().isoformat()
    failures, results = [], []

    for provider, deep_model, quick_model in providers:
        sdk_provider = 'openai' if (provider == 'google' and GEMINI_GATEWAY) else provider
        config = DEFAULT_CONFIG.copy()
        config.update(
            llm_provider=sdk_provider, deep_think_provider=sdk_provider, quick_think_provider=sdk_provider,
            deep_think_llm=deep_model, quick_think_llm=quick_model,
            output_language='Persian',
            max_debate_rounds=1,
            max_risk_discuss_rounds=1,
        )
        if provider in GATEWAY_PROVIDERS:
            config['backend_url'] = GATEWAY_URLS[provider]

        saved_key = os.environ.get('OPENAI_API_KEY')
        if sdk_provider != provider:
            config['backend_url'] = GEMINI_GATEWAY
            os.environ['OPENAI_API_KEY'] = env('GOOGLE_API_KEY')

        attempt_started = time.monotonic()
        try:
            graph = TradingAgentsGraph(selected_analysts=['market', 'news'], debug=False, config=config)
            run_state, run_decision = graph.propagate(research_ticker, today)
        except Exception as exc:
            reason = safe_reason(exc)
            failures.append((provider, type(exc).__name__, reason))
            continue
        finally:
            if sdk_provider != provider:
                if saved_key is None:
                    os.environ.pop('OPENAI_API_KEY', None)
                else:
                    os.environ['OPENAI_API_KEY'] = saved_key

        run_text = str(run_state.get('final_trade_decision') or '') if isinstance(run_state, dict) else ''
        run_side, run_resolved = side_from_decision(run_decision, run_text)
        seconds = round(time.monotonic() - attempt_started, 1)
        summary_line = extract_one_line_summary(run_text)

        results.append({
            'provider': provider, 'model': deep_model, 'seconds': seconds,
            'decision': run_decision, 'side': run_side, 'resolved': run_resolved,
            'summary': summary_line
        })

    if not results:
        raise RuntimeError('همه موتورهای هوش مصنوعی با خطا مواجه شدند.')

    # اجماع و رأی‌گیری اکثریت
    tally = {}
    for r in results:
        if r['resolved']:
            tally[r['side']] = tally.get(r['side'], 0) + 1

    top_vote = max(tally.values()) if tally else 0
    majority_sides = [s for s, n in tally.items() if n == top_vote] if tally else ['HOLD']
    side = majority_sides[0] if len(majority_sides) == 1 else 'HOLD'
    disagree = len(tally) > 1

    quote = market_data(symbol, timeframe)
    live = quote['state'] == 'open' and not quote['stale'] and quote['age'] <= tf_seconds * 2
    drift_pct = abs(quote['price'] - price_at_start) / price_at_start * 100 if price_at_start else 0.0

    band_ok, _band_drift, band_msg = check_entry_band(side, price_at_start, quote['price'])
    if drift_pct > PRICE_DRIFT_LIMIT_PCT:
        band_ok = False
        band_msg = f'قیمت {drift_pct:.2f}٪ جابه‌جا شد؛ ورود تأیید نشد.'

    # فلگ‌های ریسک
    flags = []
    if not live:
        flags.append('بازار بسته یا داده قدیمی')
    if quote['bar_lag'] > tf_seconds:
        flags.append('تأخیر کندل قیمت')
    if disagree:
        flags.append('اختلاف رأی در میزگرد ایجنت‌ها')
    if side == 'HOLD':
        flags.append('جهت نامشخص/خنثی')
    if quote['ema9'] != quote['ema21'] and ((side == 'BUY') != (quote['ema9'] > quote['ema21'])) and side != 'HOLD':
        flags.append('تعارض جهت با روند EMA')
    if quote['atr'] / quote['price'] > 0.018:
        flags.append('نوسان نامتعارف بازار')

    # فرمول جدید و سخت‌گیرانه امتیازدهی (نزدیک به واقعیت بازار)
    base_score = 70
    if len(results) > 1 and not disagree:
        base_score += 12  # پاداش اجماع ۱۰۰٪ ایجنت‌ها
    if (side == 'BUY' and quote['ema9'] > quote['ema21']) or (side == 'SELL' and quote['ema9'] < quote['ema21']):
        base_score += 10  # پاداش همسویی کامل با EMA
    if quote['atr'] / quote['price'] < 0.012:
        base_score += 5   # پاداش نوسان ایمن

    # کسر امتیاز بابت هر فلگ ریسک
    score = max(35, min(97, base_score - (len(flags) * 14)))

    rank = ('🥇 GOLD SIGNAL' if score >= 85 
            else '🟢 SEMI SAFE' if score >= 70 
            else '🟡 HIGH CAUTION' if score >= 55 
            else '🔴 RISKY SIGNAL')

    side_fa = {'BUY': '🟢 خرید (BUY)', 'SELL': '🔴 فروش (SELL)', 'HOLD': '🟡 خنثی/انتظار (HOLD)'}[side]

    # سطوح ورود و تارگت‌ها
    if side == 'HOLD':
        levels = f"📍 Reference price: {quote['price']:.5f}\n⛔ Levels: No entry (Neutral/Hold)"
    elif live and band_ok:
        entry = quote['ask'] if side == 'BUY' else quote['bid']
        risk = max(quote['atr'], entry * 0.0005)
        half_zone = quote['atr'] * ZONE_ATR_FRACTION
        zone_low, zone_high = entry - half_zone, entry + half_zone
        if side == 'BUY':
            sl, tp1, tp2 = entry - risk, entry + 1.5 * risk, entry + 2.5 * risk
        else:
            sl, tp1, tp2 = entry + risk, entry - 1.5 * risk, entry - 2.5 * risk
        levels = (f'🎯 Entry zone: {zone_low:.2f} – {zone_high:.2f}\n'
                  f'📌 Entry: {entry:.2f}\n'
                  f'🛑 Stop Loss: {sl:.2f}  |  1R\n'
                  f'🥇 TP1: {tp1:.2f}  |  RR 1:1.5\n'
                  f'🥈 TP2: {tp2:.2f}  |  RR 1:2.5')
    else:
        levels = f'⛔ Entry: not confirmed. {band_msg}'

    # آماده‌سازی خطوط میزگرد ایجنت‌ها
    agent_board = []
    for r in results:
        e_icon = '🟢' if r['side'] == 'BUY' else '🔴' if r['side'] == 'SELL' else '🟡'
        agent_board.append(f"• {ENGINE_NAMES[r['provider']]}: {e_icon} {r['side']} | {r['summary']}")
    agents_summary_text = '\n'.join(agent_board)

    cost_text = calculate_cost_toman(plan, len(results))
    flags_text = '✅ بدون فلگ قرمز | داده زنده' if not flags else ' | '.join(flags)

    # پیام نهایی تک‌صفحه‌ای و لوکس
    message = (
        f"{BAR}\n"
        f"🚨 {label} | {symbol}\n"
        f"{rank}  |  امتیاز: {score}/100\n"
        f"{BAR}\n"
        f"🧭 جهت: {side_fa} [اجماع {top_vote} از {len(results)}]\n"
        f"⏱ تایم‌فریم: {timeframe} | ساعت: {quote['stamp'].astimezone(TEHRAN).strftime('%H:%M:%S')}\n\n"
        f"{levels}\n\n"
        f"{BAR}\n"
        f"🗳 اتاق فکر و آرای ایجنت‌ها:\n"
        f"{agents_summary_text}\n"
        f"⚖️ جمع‌بندی نهایی مدیر: {side}\n\n"
        f"🚩 ریسک: {flags_text}\n"
        f"💰 برآورد هزینه این اجرا: {cost_text}\n"
        f"{BAR}"
    )

    print(message)
    notify(f'{rank} | {asset} | {score}/100', message,
           'high' if score < 60 else 'default',
           'chart_with_upwards_trend' if score >= 80 else 'bell')

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        notify('🚨 خطای TradingAgents', f'خطا در تحلیل: {clip(exc, 300)}', 'urgent', 'warning')
        sys.exit(1)
