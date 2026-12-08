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
import time
import traceback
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
# Gateway routing per provider. OpenAI and Grok use the OpenAI-compatible 1xAi route (https://1xai.ir/v1);
# Claude uses the native 1xAi Anthropic route (a different URL). Gemini always talks to Google directly.
GATEWAY_URLS = {
    'openai': env('ONE_XAI_BASE_URL').rstrip('/'),
    'xai': env('ONE_XAI_BASE_URL').rstrip('/'),
    'anthropic': (env('ANTHROPIC_BASE_URL')
                  or (ONE_XAI_ANTHROPIC_URL if env('ANTHROPIC_API_KEY').startswith('1xai-') else '')).rstrip('/'),
}
# The official SDKs read these env vars when they build their clients. GitHub passes '' for unset
# variables, so assign directly: setdefault would keep the empty string.
for _name, _url in GATEWAY_URLS.items():
    if _url:
        os.environ[_name.upper() + '_BASE_URL'] = _url
GATEWAY_PROVIDERS = tuple(_name for _name, _url in GATEWAY_URLS.items() if _url)
# Gemini goes through the 1xAi gateway (OpenAI-compatible route) when its key is a 1xai-* key,
# or when TA_GEMINI_VIA_1XAI=true. Otherwise it talks to Google directly with a real Google key.
GEMINI_GATEWAY = env('ONE_XAI_BASE_URL').rstrip('/') if (
    env('GOOGLE_API_KEY').startswith('1xai-') or env('TA_GEMINI_VIA_1XAI').lower() in ('1', 'true', 'yes')) else ''
LIST_PROBE_LIMIT = 12    # most Gemini models probed by --list-models
# Assets that follow the weekly FX/gold session (closed Fri 17:00 to Sun 17:00 New York).
# Crypto trades 24/7 and is not checked here.
WEEKLY_SESSION_ASSETS = {'GOLD', 'GBPUSD', 'EURUSD'}

# asset: (feed symbol candidates, Persian label, research ticker for the TradingAnalysts)
# Feed symbols for XAUT, TRX, XRP, DOGE and ADA are NOT yet verified on biquote; a wrong one stops
# that asset with a clear 'symbol not found' message and never produces a signal.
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
TIMEFRAMES = {'15m': 15, '30m': 30, '60m': 60}
INTERVALS = {'15m': '15m', '30m': '30m', '60m': '1h'}  # biquote interval names
MIN_BARS = 30

# Cheap fallback model for Gemini (used when the premium engine fails). Override with TA_FALLBACK_MODEL.
FALLBACK_MODEL = env('TA_FALLBACK_MODEL', 'gemini-3.5-flash-lite')
# provider, key env, deep-model var, quick-model var, last-resort deep, last-resort quick
PROVIDERS = (
    ('anthropic', 'ANTHROPIC_API_KEY', 'TA_CLAUDE_MODEL', 'TA_CLAUDE_QUICK_MODEL', 'claude-haiku-5-5', 'claude-haiku-5-5'),
    ('xai', 'XAI_API_KEY', 'TA_GROK_MODEL', 'TA_GROK_MODEL', 'grok-4.20-multi-agent', 'grok-4.20-multi-agent'),
    ('google', 'GOOGLE_API_KEY', 'TA_GEMINI_MODEL', 'TA_GEMINI_QUICK_MODEL', FALLBACK_MODEL, FALLBACK_MODEL),
    ('openai', 'OPENAI_API_KEY', 'TA_OPENAI_MODEL', 'TA_OPENAI_QUICK_MODEL', 'gpt-5', 'gpt-5-mini'),
)

# Grok budget: calls per plan per Tehran day. Counted BEFORE the request, because a failed call can still cost.
GROK_CALLS = {'NORMAL': 2, 'VIP': 4}
GROK_STATE = 'grok_usage.json'  # kept between runs by an Actions cache step in ta.yml
# When Grok is over budget or fails: first of these with a key runs in the same cycle (unless one already does).
GROK_SUBSTITUTES = ('google', 'openai')

RATINGS = {'BUY': 'BUY', 'OVERWEIGHT': 'BUY', 'SELL': 'SELL', 'UNDERWEIGHT': 'SELL', 'HOLD': 'HOLD'}
ENGINE_NAMES = {'anthropic': 'Claude', 'xai': 'Grok', 'google': 'Gemini', 'openai': 'OpenAI'}
OPENAI_DEFAULT_BASES = {'openai': 'https://api.openai.com/v1', 'xai': 'https://api.x.ai/v1'}
MAX_EXTRA_PARTS = 6      # hard cap on 'continuation' notifications per run
EXTRA_PART_LIMIT = 3400  # payload bytes per continuation message

def grok_allowed(plan):
    """True if one more Grok call fits today's budget for this plan. Records the call when True."""
    today = dt.datetime.now(TEHRAN).date().isoformat()
    key = f'{today}|{plan}'
    state = {}
    if os.path.exists(GROK_STATE):
        try:
            with open(GROK_STATE, encoding='utf-8') as handle:
                state = json.load(handle)
        except (OSError, ValueError):
            state = {}
    state = {k: v for k, v in state.items() if k.startswith(today)}  # keep today's counters only
    used = int(state.get(key, 0))
    if used >= GROK_CALLS.get(plan, 0):
        return False
    state[key] = used + 1
    with open(GROK_STATE, 'w', encoding='utf-8') as handle:
        json.dump(state, handle, ensure_ascii=False)
    return True

def add_substitute(all_providers, providers):
    """Grok failed or is over budget: schedule one substitute unless a substitute already runs this cycle."""
    scheduled = {row[0] for row in providers}
    if any(name in scheduled for name in GROK_SUBSTITUTES):
        return
    for row in all_providers:
        if row[0] in GROK_SUBSTITUTES:
            providers.append(row)
            print(f'Grok unavailable: scheduling {row[0]} ({row[2]}) as substitute')
            return

def clip(text, limit):
    """Trim to at most `limit` UTF-8 bytes without splitting a character."""
    text = str(text)
    raw = text.encode('utf-8')
    if len(raw) <= limit:
        return text
    return raw[:max(0, limit - 4)].decode('utf-8', 'ignore').rstrip() + ' …'

def take_safe(raw, limit):
    """Prefix of `raw` up to `limit` bytes, stepping back over a partially cut UTF-8 char."""
    end = min(limit, len(raw))
    while end > 0 and end < len(raw) and (raw[end] & 0xC0) == 0x80:
        end -= 1
    return raw[:end]

def split_rest(raw, offset):
    """Slice the rest of `raw` into whole-safe continuation parts."""
    parts = []
    while offset < len(raw) and len(parts) < MAX_EXTRA_PARTS:
        piece = take_safe(raw[offset:], EXTRA_PART_LIMIT)
        # Prefer cutting on a newline when one sits reasonably far inside the window.
        if offset + len(piece) < len(raw):
            nl = piece.rfind(b'\n')
            if nl > EXTRA_PART_LIMIT // 2:
                piece = piece[:nl + 1]
        parts.append(piece.decode('utf-8', 'ignore'))
        offset += len(piece)
    return parts

def redact(text):
    """Hide secrets before any text goes to ntfy: exact env values first, then key-like tokens."""
    text = str(text)
    for name in ('ANTHROPIC_API_KEY', 'XAI_API_KEY', 'GOOGLE_API_KEY', 'OPENAI_API_KEY',
                 'FRED_API_KEY', 'NTFY_TOPIC'):
        value = env(name)
        if len(value) >= 6:
            text = text.replace(value, '***')
    return re.sub(r'\b(?:sk|xai|1xai)[-_][-_A-Za-z0-9]{8,}|AIza[-_A-Za-z0-9]{20,}', '***', text)

def safe_reason(exc):
    """One-line, secret-free reason for a failure."""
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

class SymbolNotFound(RuntimeError):
    """The feed answered 404: unknown symbol, or one that has not quoted for over 7 days."""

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
    """ISO-8601 to an aware UTC datetime (tolerates 7-digit fractions). None if unparseable."""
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
    """Latest quote plus closed OHLC bars. Raises SymbolNotFound if the feed has no such symbol."""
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
    # The feed returns bars newest-first; every indicator below needs oldest-first.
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
    """Resolve the feed symbol for an asset; doubles as the pre-flight data check."""
    for symbol in candidates:
        try:
            return symbol, market_data(symbol, timeframe)
        except SymbolNotFound:
            print(f'biquote has no symbol {symbol}')
    raise RuntimeError('Price feed has none of these symbols: ' + ', '.join(candidates))

def catalog_model(provider, mode):
    """First model the installed TradingAgents lists for this provider/mode, else ''."""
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
    """Model per provider: repo variable, then the package's own defaults, then a last resort."""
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
    """Map the TradingAgents rating to BUY/SELL/HOLD. Returns (side, resolved).

    An unreadable rating is reported as HOLD/unresolved; a direction is never invented.
    """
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

def agent_notes(text, limit=4):
    """Short Persian notes for the agents, taken from the analysis text (no extra model call).

    Keeps the first `limit` non-empty bullet-style lines, trimmed to 180 characters each.
    Headings, rule lines and markdown tables are skipped.
    """
    notes = []
    for raw_line in str(text or '').splitlines():
        line = raw_line.strip().lstrip('-*•0123456789.)( ').strip()
        line = re.sub(r'\*\*', '', line)
        if len(line) < 25 or line.startswith(('#', '|', '=', '-', '━')):
            continue
        if re.match(r'^[A-Za-z ]{3,}:?$', line):
            continue
        notes.append(line[:180].rstrip() + ('…' if len(line) > 180 else ''))
        if len(notes) >= limit:
            break
    return notes

def http_post(url, headers, body, timeout=45):
    """POST JSON. Returns (status, text); status 0 means the request never got an answer."""
    req = Request(url, data=json.dumps(body).encode('utf-8'), method='POST',
                  headers={'Content-Type': 'application/json', 'User-Agent': 'TradingAgents-Signal/1.0', **headers})
    try:
        with urlopen(req, timeout=timeout) as response:
            return response.status, response.read().decode('utf-8', 'replace')
    except HTTPError as exc:
        return exc.code, exc.read().decode('utf-8', 'replace')
    except (URLError, TimeoutError, OSError) as exc:
        return 0, f'{type(exc).__name__}: {exc}'

def probe_request(provider, key, model):
    """(url, headers, body) of a one-token request for this provider and model."""
    ping = [{'role': 'user', 'content': 'ping'}]
    if provider == 'anthropic':
        base = GATEWAY_URLS['anthropic'] or 'https://api.anthropic.com'
        return (base + '/v1/messages', {'x-api-key': key, 'anthropic-version': '2023-06-01'},
                {'model': model, 'max_tokens': 8, 'messages': ping})
    if provider == 'google' and GEMINI_GATEWAY:
        return (GEMINI_GATEWAY + '/chat/completions', {'Authorization': 'Bearer ' + key},
                {'model': model, 'messages': ping, 'max_tokens': 16})
    if provider == 'google':
        return ('https://generativelanguage.googleapis.com/v1beta/models/' + urlquote(model, safe='')
                + ':generateContent', {'x-goog-api-key': key},
                {'contents': [{'parts': [{'text': 'ping'}]}], 'generationConfig': {'maxOutputTokens': 8}})
    base = GATEWAY_URLS.get(provider) or OPENAI_DEFAULT_BASES[provider]
    body = {'model': model, 'messages': ping}
    body['max_completion_tokens' if provider == 'openai' else 'max_tokens'] = 16
    return base + '/chat/completions', {'Authorization': 'Bearer ' + key}, body

def api_error_text(raw):
    """Short, secret-free error message out of an API error body."""
    try:
        data = json.loads(raw)
        err = data.get('error', data) if isinstance(data, dict) else data
        if isinstance(err, dict):
            err = err.get('message') or err.get('type') or err
        raw = err
    except ValueError:
        pass
    return redact(' '.join(str(raw).split()))[:240]

def test_engines():
    """One tiny request per configured engine and model; the verdict goes to ntfy."""
    lines, bad = [], 0
    if not any(env(row[1]) for row in PROVIDERS):
        bad += 1
        lines.append('🔑 هیچ کلید موتوری تنظیم نشده است')
    for provider, key_var, deep_var, quick_var, fb_deep, fb_quick in PROVIDERS:
        name, key = ENGINE_NAMES[provider], env(key_var)
        if not key:
            lines.append(f'🔑 {name} | کلید تنظیم نشده ({key_var})')
            continue
        models = []
        for model in (env(deep_var) or fb_deep, env(quick_var) or fb_quick):
            if model not in models:
                models.append(model)
        base = GATEWAY_URLS.get(provider) or (GEMINI_GATEWAY if provider == 'google' else '') or 'مسیر رسمی'
        for model in models:
            url, headers, body = probe_request(provider, key, model)
            began = time.monotonic()
            status, raw = http_post(url, headers, body)
            seconds = round(time.monotonic() - began, 1)
            if 200 <= status < 300:
                lines.append(f'✅ {name} | {model} | {seconds}s\n    🌐 {base}')
            else:
                bad += 1
                lines.append(f'❌ {name} | {model} | HTTP {status or "—"}\n    🌐 {base}\n'
                             f'    علت: {api_error_text(raw)}')
    verdict = 'همهٔ موتورها سالم‌اند.' if not bad else f'{bad} مورد خطا دارد؛ علت هر کدام بالا نوشته شده است.'
    report = f'{BAR}\n🔌 تست اتصال موتورها\n{BAR}\n' + '\n'.join(lines) + f'\n{BAR}\n{verdict}'
    print(report)
    sent = notify('🔌 تست اتصال موتورها', report, 'high' if bad else 'default',
                  'warning' if bad else 'white_check_mark')
    return bad == 0 and sent

def list_models():
    """List the Gemini models the gateway offers and probe each with one tiny request."""
    base = env('ONE_XAI_BASE_URL').rstrip('/')
    key = env('GOOGLE_API_KEY') or env('XAI_API_KEY')
    if not base or not key:
        return notify('❌ فهرست مدل‌ها', 'ONE_XAI_BASE_URL یا کلید تنظیم نشده است.', 'high', 'warning')
    req = Request(base + '/models', headers={'Authorization': 'Bearer ' + key,
                                             'User-Agent': 'TradingAgents-Signal/1.0'})
    try:
        with urlopen(req, timeout=30) as response:
            data = json.loads(response.read().decode('utf-8', 'replace'))
    except Exception as exc:
        return notify('❌ فهرست مدل‌ها', safe_reason(exc), 'high', 'warning')
    items = data.get('data', []) if isinstance(data, dict) else []
    ids = sorted({str(m.get('id', '')) for m in items if isinstance(m, dict) and m.get('id')})
    gemini = [i for i in ids if 'gemini' in i.lower()]
    lines, bad = [], 0
    for model in gemini[:LIST_PROBE_LIMIT]:
        began = time.monotonic()
        status, raw = http_post(base + '/chat/completions', {'Authorization': 'Bearer ' + key},
                                {'model': model, 'messages': [{'role': 'user', 'content': 'ping'}], 'max_tokens': 16})
        seconds = round(time.monotonic() - began, 1)
        if 200 <= status < 300:
            lines.append(f'✅ {model} | {seconds}s')
        else:
            bad += 1
            lines.append(f'❌ {model} | HTTP {status or "—"} | {api_error_text(raw)[:100]}')
    rest = gemini[LIST_PROBE_LIMIT:]
    if rest:
        lines.append('امتحان‌نشده: ' + ', '.join(rest))
    if not gemini:
        lines.append('هیچ مدل Gemini در فهرست نبود. تعداد کل مدل‌ها: ' + str(len(ids)))
    report = f'{BAR}\n📋 مدل‌های Gemini در 1xAi ({len(gemini)})\n{BAR}\n' + '\n'.join(lines)
    print(report)
    return notify('📋 مدل‌های Gemini', report, 'high' if bad else 'default', 'warning' if bad else 'clipboard')

def run_all_assets():
    """TA_ASSET=ALL: run every asset in its own process, so one failure does not stop the others."""
    codes = {}
    for name in ASSETS:
        print(f'=== {name} ===', flush=True)
        child_env = dict(os.environ, TA_ASSET=name)
        codes[name] = subprocess.run([sys.executable, __file__], env=child_env).returncode
    failed = [n for n, c in codes.items() if c != 0]
    summary = '\n'.join(f"{'✅' if c == 0 else '❌'} {n}" for n, c in codes.items())
    notify('📋 خلاصهٔ اجرای همهٔ دارایی‌ها',
           f'{BAR}\n{summary}\n{BAR}\nناموفق: {len(failed)} از {len(codes)}',
           'high' if failed else 'default', 'warning' if failed else 'white_check_mark')
    return 1 if failed else 0

def main():
    if '--list-models' in sys.argv:
        raise SystemExit(0 if list_models() else 1)

    if '--test-ntfy' in sys.argv:
        ok = notify('TradingAgents test', '✅ اتصال ntfy برقرار است.', tags='white_check_mark')
        raise SystemExit(0 if ok else 1)

    if '--test-engines' in sys.argv:
        raise SystemExit(0 if test_engines() else 1)

    started = time.monotonic()
    asset = env('TA_ASSET', 'GOLD').upper()
    if asset == 'ALL':
        raise SystemExit(run_all_assets())
    timeframe = env('TA_TIMEFRAME', '30m').lower()
    if asset not in ASSETS:
        raise ValueError(f'Unknown asset {asset}; choose one of ' + ', '.join(ASSETS) + ', ALL')
    if timeframe not in TIMEFRAMES:
        raise ValueError(f'Unsupported timeframe {timeframe}; choose 15m, 30m or 60m')
    candidates, label, research_ticker = ASSETS[asset]
    tf_seconds = TIMEFRAMES[timeframe] * 60

    # Weekly session guard for FX and gold: while closed, no symbol lookup, no model call, no token spend.
    if asset in WEEKLY_SESSION_ASSETS:
        is_open, session_msg = forex_session()
        if not is_open:
            print(session_msg)
            notify(f'⏸ {label} | بازار بسته است',
                   f'{session_msg}\nتحلیل اجرا نشد و توکنی مصرف نشد.', 'default', 'hourglass')
            return

    if not any(env(row[1]) for row in PROVIDERS):
        raise RuntimeError('No model API key configured (Claude/Grok/Gemini/OpenAI)')

    # Pre-flight: resolve the symbol and check market data before spending model tokens.
    symbol, start_quote = first_quote(candidates, timeframe)
    price_at_start = start_quote['price']
    notify('🔎 شروع تحلیل بازار',
           f'در حال تحلیل {label} با نماد {symbol} و تایم‌فریم {timeframe}.', tags='mag')

    # Upstream TradingAgents graph and agents, unchanged.
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    providers = resolve_models(DEFAULT_CONFIG)
    all_providers = list(providers)  # Grok substitutes are picked from here
    run_all = env('TA_RUN_ALL').lower() in ('1', 'true', 'yes')
    if not run_all:
        # Cost guard: one premium engine per run (first configured Claude, Grok or OpenAI),
        # then Gemini as the cheap fallback if it fails. Other premium engines are not called.
        premium = [p for p in providers if p[0] != 'google'][:1]
        cheap = [p for p in providers if p[0] == 'google'][:1]
        providers = (premium + cheap) or providers
    plan = env('TA_PLAN', 'NORMAL').upper()
    today = dt.datetime.now(UTC).date().isoformat()
    failures, results = [], []
    for provider, deep_model, quick_model in providers:
        # Grok budget: skip the call once today's allowance for this plan is used up.
        if provider == 'xai' and not grok_allowed(plan):
            reason = f'سقف امروز ({GROK_CALLS.get(plan, 0)} تماس برای {plan}) پر شده است'
            failures.append((provider, 'Budget', reason))
            notify('⏭ Grok: سقف امروز پر شد', reason + '؛ Grok صدا زده نشد.', 'default', 'hourglass')
            add_substitute(all_providers, providers)
            continue
        # Gemini via the gateway is driven through the package's OpenAI-compatible client.
        sdk_provider = 'openai' if (provider == 'google' and GEMINI_GATEWAY) else provider
        config = DEFAULT_CONFIG.copy()
        config.update(
            llm_provider=sdk_provider, deep_think_provider=sdk_provider, quick_think_provider=sdk_provider,
            deep_think_llm=deep_model, quick_think_llm=quick_model,
            output_language='Persian',
            max_debate_rounds=int(env('TA_DEBATE_ROUNDS', '1')),
            max_risk_discuss_rounds=int(env('TA_RISK_ROUNDS', '1')),
        )
        # Providers with a gateway URL (1xAi) are pointed at it; the SDK env vars were set at startup.
        if provider in GATEWAY_PROVIDERS:
            config['backend_url'] = GATEWAY_URLS[provider]
            print(f'provider {provider}: base_url={GATEWAY_URLS[provider]}')
        saved_key = os.environ.get('OPENAI_API_KEY')
        if sdk_provider != provider:
            config['backend_url'] = GEMINI_GATEWAY
            os.environ['OPENAI_API_KEY'] = env('GOOGLE_API_KEY')
            print(f'provider {provider}: via gateway {GEMINI_GATEWAY} (OpenAI-compatible client)')
        attempt_started = time.monotonic()
        try:
            graph = TradingAgentsGraph(selected_analysts=['market', 'news'], debug=False, config=config)
            run_state, run_decision = graph.propagate(research_ticker, today)
        except Exception as exc:
            reason = safe_reason(exc)
            failures.append((provider, type(exc).__name__, reason))
            print(f'provider {provider} failed: {reason}')
            traceback.print_exc()
            notify(f'⚠️ {ENGINE_NAMES[provider]} اجرا نشد | {asset}',
                   f'مدل: {deep_model}\nعلت: {reason}\nتلاش با موتور بعدی در همین ران (در صورت وجود).',
                   'high', 'warning')
            if provider == 'xai':
                add_substitute(all_providers, providers)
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
        results.append({'provider': provider, 'model': deep_model, 'seconds': seconds,
                        'decision': run_decision, 'text': run_text,
                        'side': run_side, 'resolved': run_resolved})
        notify(f'✅ {ENGINE_NAMES[provider]} تحلیل کرد | {asset}',
               f'مدل: {deep_model}\nرتبه: {run_decision} ← {run_side}\nزمان: {seconds} ثانیه',
               'default', 'white_check_mark')
        if not run_all:
            break

    if not results:
        summary = '; '.join(f'{name}: {reason}' for name, _kind, reason in failures) or 'no engine had a key'
        raise RuntimeError(f'All configured AI providers failed ({summary})')

    chosen = results[0]
    decision, final_text = chosen['decision'], chosen['text']
    # جهت سیگنال همیشه از رتبهٔ داور (موتور اول) است؛ رأی موتورها فقط برای گزارش اختلاف است.
    side, resolved = chosen['side'], chosen['resolved']
    vote_line, disagree = '', False
    if len(results) > 1:
        tally = {}
        for r in results:
            if r['resolved']:
                tally[r['side']] = tally.get(r['side'], 0) + 1
        vote_line = ' | '.join(f"{ENGINE_NAMES[r['provider']]}: {r['side'] if r['resolved'] else '؟'}"
                               for r in results)
        disagree = len({r['side'] for r in results if r['resolved']}) > 1
        if tally:
            top = max(tally.values())
            leaders = [s for s, n in tally.items() if n == top]
            majority = leaders[0] if len(leaders) == 1 else 'HOLD'
            if majority != side:
                disagree = True
    lines = [f"موتور: {ENGINE_NAMES[chosen['provider']]} / {chosen['model']}"]
    if vote_line:
        lines.append('رأی موتورها: ' + vote_line)
    lines.append(f'رتبه: {decision}')
    analysis = ('\n'.join(lines) + '\n' + final_text).strip()
    print(analysis)

    # Refresh the price only after analysis, right before building the signal.
    quote = market_data(symbol, timeframe)
    live = quote['state'] == 'open' and not quote['stale'] and quote['age'] <= tf_seconds * 2
    drift_pct = abs(quote['price'] - price_at_start) / price_at_start * 100 if price_at_start else 0.0
    # Entry-band guard: the price the analysis started from must stay within the limit of the live price.
    band_ok, _band_drift, band_msg = check_entry_band(side, price_at_start, quote['price'])
    if drift_pct > PRICE_DRIFT_LIMIT_PCT:
        band_ok = False
        band_msg = f'قیمت {drift_pct:.2f}٪ جابه‌جا شد؛ ورود تأیید نشد.'

    # Risk flags (red flags reduce the score). Kept deterministic: no model judgement here.
    flags = []
    if not live:
        flags.append('بازار باز نیست یا داده قدیمی است')
    if quote['bar_lag'] > tf_seconds:
        flags.append('تأخیر کندل نسبت به تایم‌فریم')
    if disagree:
        flags.append('اختلاف رأی موتورها')
    if side == 'HOLD':
        flags.append('جهت نامشخص یا خنثی')
    if quote['ema9'] != quote['ema21'] and ((side == 'BUY') != (quote['ema9'] > quote['ema21'])) and side != 'HOLD':
        flags.append('تعارض جهت با EMA')
    if quote['atr'] / quote['price'] > 0.02:
        flags.append('نوسان نسبی بسیار بالا')
    score = max(0, 100 - len(flags))
    rank = ('🥇 GOLD SIGNAL' if score >= 80 else '🟢 SEMI SAFE' if score >= 60
            else '🟡 HIGH CAUTION' if score >= 50 else '🔴 RISKY SIGNAL')
    side_fa = {'BUY': '🟢 خرید (BUY)', 'SELL': '🔴 فروش (SELL)',
               'HOLD': '🟡 خنثی/انتظار (HOLD)'}[side]

    # English levels for the trader; Persian notes follow in the analysis part.
    if side == 'HOLD':
        levels = (f"📍 Reference price: {quote['price']:.5f}\n"
                  '⛔ Levels: neutral direction, no entry is issued.')
    elif live and band_ok:
        entry = quote['ask'] if side == 'BUY' else quote['bid']
        # ATR-based risk. TP1=1.5R, TP2=2.5R. A tight floor keeps the stop from collapsing on flat bars.
        risk = max(quote['atr'], entry * 0.0005)
        half_zone = quote['atr'] * ZONE_ATR_FRACTION
        zone_low, zone_high = entry - half_zone, entry + half_zone
        if side == 'BUY':
            sl, tp1, tp2 = entry - risk, entry + 1.5 * risk, entry + 2.5 * risk
        else:
            sl, tp1, tp2 = entry + risk, entry - 1.5 * risk, entry - 2.5 * risk
        levels = (f'🎯 Entry zone: {zone_low:.5f} – {zone_high:.5f}\n'
                  f'📌 Entry: {entry:.5f}\n'
                  f'🛑 Stop Loss: {sl:.5f}  |  1R\n'
                  f'🥇 TP1: {tp1:.5f}  |  RR 1:1.5\n'
                  f'🥈 TP2: {tp2:.5f}  |  RR 1:2.5')
    elif not band_ok:
        levels = f'⛔ Entry: not confirmed. {band_msg}'
    else:
        levels = '⛔ Entry: market closed or data stale, no entry is issued.'

    flags_text = '\n'.join(f'🔻 {flag} (-1)' for flag in flags) if flags else '✅ فلگ قرمز شناسایی نشد'
    stamp_text = quote['stamp'].strftime('%Y-%m-%d %H:%M:%S UTC')
    tehran_text = quote['stamp'].astimezone(TEHRAN).strftime('%H:%M:%S')
    notes = agent_notes(final_text)
    notes_text = '\n'.join(f'• {n}' for n in notes) if notes else '• یادداشت تحلیلی در متن مدل پیدا نشد.'
    head = (
        f'{BAR}\n🚨 {label} | {symbol}\n{BAR}\n'
        f'{rank}  |  امتیاز: {score}/100\n\n'
        f'🧭 جهت: {side_fa}\n⏱ تایم‌فریم: {timeframe}\n'
        f'🕒 زمان آخرین تیک: {stamp_text} | ساعت تهران: {tehran_text}\n'
        f"📡 عمر داده: {int(quote['age'])} ثانیه | وضعیت بازار: {quote['state']}\n"
        f"🏦 منبع قیمت: {quote['source']} | Bid: {quote['bid']:.5f} | Ask: {quote['ask']:.5f}\n\n"
        f'{levels}\n\n'
        f'{BAR}\n🧠 نکات ایجنت‌ها\n{notes_text}\n\n'
        f'🚩 کنترل ریسک ({len(flags)} فلگ قرمز)\n{flags_text}\n\n'
        f'{BAR}\n🧠 تحلیل TradingAgents\n'
    )
    tail = ('\n\n⚠️ امتیاز فقط ۱۰۰ منهای تعداد فلگ‌های قرمز است؛ احتمال برد نیست.\n'
            '🤖 Powered by TradingAgents | پژوهشی، بدون اجرای سفارش')
    # ntfy caps one message near 4 KB. The main signal keeps head/levels/flags intact;
    # whatever does not fit in the analysis part continues in numbered follow-up pushes.
    room = 3600 - len(head.encode('utf-8')) - len(tail.encode('utf-8'))
    raw_analysis = analysis.encode('utf-8')
    main_bytes = take_safe(raw_analysis, max(room, 400))
    if len(main_bytes) < len(raw_analysis):
        nl = main_bytes[:-1].rfind(b'\n')
        if nl > max(room, 400) // 2:
            main_bytes = main_bytes[:nl + 1]
    main_part = main_bytes.decode('utf-8', 'ignore')
    rest_parts = split_rest(raw_analysis, len(main_bytes))
    signal = head + main_part + tail
    deliveries = [notify(f'{rank} | {asset} | {score}/100', signal,
                         'high' if score < 60 else 'default',
                         'warning' if score < 60 else 'chart_with_upwards_trend')]
    print(signal)
    total_parts = 1 + len(rest_parts)
    for index, part in enumerate(rest_parts, start=2):
        deliveries.append(notify(f'{rank} | {asset} | ادامهٔ تحلیل {index}/{total_parts}',
                                 part, 'default', 'page_facing_up'))
        print('\n--- ادامهٔ تحلیل (%d/%d) ---\n%s' % (index, total_parts, part))
    delivered = sum(1 for ok in deliveries if ok)

    elapsed = round(time.monotonic() - started, 1)
    tried = {r['provider'] for r in results} | {f[0] for f in failures}
    engine_lines = [f"✅ {ENGINE_NAMES[r['provider']]} | {r['model']} | {r['side']} | {r['seconds']}s"
                    for r in results]
    engine_lines += [f'❌ {ENGINE_NAMES[name]} | {clip(reason, 120)}' for name, _kind, reason in failures]
    engine_lines += [f'⏭ {ENGINE_NAMES[name]} | امتحان نشد (موتور قبلی موفق بود)'
                     for name, _deep, _quick in providers if name not in tried]
    engine_lines += [f'🔑 {ENGINE_NAMES[row[0]]} | کلید تنظیم نشده' for row in PROVIDERS if not env(row[1])]
    provider_report = (
        f'{BAR}\n📊 گزارش عملکرد موتورهای AI و Agentها\n{BAR}\n'
        f'📌 دارایی: {asset} | نماد: {symbol} | تایم‌فریم: {timeframe}\n'
        f"🏦 منبع قیمت: {quote['source']}\n"
        f"🧠 حالت: {'همهٔ موتورها (با رأی‌گیری)' if run_all else 'یک موتور پریمیوم + جایگزین ارزان (Gemini)'}\n"
        + '\n'.join(engine_lines) + '\n'
        f"🌐 مسیر Claude: {GATEWAY_URLS['anthropic'] or 'api.anthropic.com'}\n"
        f'⌛ کل زمان گردش‌کار تا انتشار: {elapsed} ثانیه\n'
        '🧩 Agentهای درخواستی از TradingAgents: Market و News\n'
        f'📨 تحویل اعلان ntfy: {delivered} از {total_parts} پیام\n'
        f' حجم تحلیل: {len(raw_analysis)} بایت در {total_parts} بخش\n'
        f'{BAR}'
    )
    notify(f'📊 گزارش اجرای AI | {asset}', provider_report, 'default', 'bar_chart')
    print('\n' + provider_report)

if __name__ == '__main__':
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        traceback.print_exc()
        notify('🚨 خطای TradingAgents',
               f'تحلیل کامل نشد: {type(exc).__name__}: {clip(exc, 600)}\n'
               'این اعلان سیگنال نیست؛ لاگ Actions را بررسی کنید.',
               'urgent', 'warning')
        raise SystemExit(1)
