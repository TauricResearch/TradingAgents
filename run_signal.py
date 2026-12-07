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
import signal
import sys
import time
import traceback
from contextlib import contextmanager
from urllib.error import HTTPError, URLError
from urllib.parse import quote as urlquote, urlencode
from urllib.request import Request, urlopen

UTC = dt.timezone.utc
BIQUOTE = 'https://biquote.io/api'
BAR = '━━━━━━━━━━━━━━━━━━'


def env(name, default=''):
    """GitHub passes '' for unset vars/secrets; treat blank as missing."""
    value = (os.getenv(name) or '').strip()
    return value or default


SERVER = env('NTFY_SERVER', 'https://ntfy.sh').rstrip('/')
TOPIC = env('NTFY_TOPIC')
PLAN = env('TA_PLAN', 'NORMAL').upper()

# Keep run models aligned with engines_test by default.
TEST_MODELS = {
    'anthropic': env('TA_TEST_CLAUDE_MODEL', 'claude-haiku-4-5'),
    'xai': env('TA_TEST_GROK_MODEL', 'grok-4.20-multi-agent'),
    'google': env('TA_TEST_GEMINI_MODEL', 'gemini-3.5-flash-lite'),
    'openai': env('TA_TEST_OPENAI_MODEL', 'gpt-5-mini'),
}
LOCK_TEST_MODELS = env('TA_LOCK_TEST_MODELS', '1').lower() in ('1', 'true', 'yes')

# Runtime / cost guards
MAX_PROVIDER_ATTEMPTS_DEFAULT = '3' if PLAN == 'VIP' else '2'
MAX_PROVIDER_ATTEMPTS = max(1, int(env('TA_MAX_PROVIDER_ATTEMPTS', MAX_PROVIDER_ATTEMPTS_DEFAULT)))
PROVIDER_TIMEOUT_SEC_DEFAULT = '120' if PLAN == 'VIP' else '85'
PROVIDER_TIMEOUT_SEC = max(20, int(env('TA_PROVIDER_TIMEOUT_SEC', PROVIDER_TIMEOUT_SEC_DEFAULT)))
MAX_TOTAL_RUN_SEC_DEFAULT = '1800' if PLAN == 'VIP' else '900'
MAX_TOTAL_RUN_SEC = max(120, int(env('TA_MAX_TOTAL_RUN_SEC', MAX_TOTAL_RUN_SEC_DEFAULT)))

# asset: (feed symbol candidates, Persian label, research ticker for the TradingAgents analysts)
ASSETS = {
    'GOLD': (('XAUUSD',), 'طلا', 'GC=F'),
    'NASDAQ': (('NAS100', 'USTEC', 'US100', 'NDX'), 'نزدک', '^NDX'),
    'DOW': (('US30', 'DJ30', 'WS30'), 'داوجونز', '^DJI'),
    'GBPUSD': (('GBPUSD',), 'پوند/دلار', 'GBPUSD=X'),
    'EURUSD': (('EURUSD',), 'یورو/دلار', 'EURUSD=X'),
    'BTC': (('BTCUSD',), 'بیت‌کوین', 'BTC-USD'),
    'ETH': (('ETHUSD',), 'اتریوم', 'ETH-USD'),
    'SOL': (('SOLUSD',), 'سولانا', 'SOL-USD'),
}
TIMEFRAMES = {'15m': 15, '30m': 30, '60m': 60}
INTERVALS = {'15m': '15m', '30m': '30m', '60m': '1h'}  # biquote interval names
MIN_BARS = 30

# provider, key env, deep-model var, quick-model var, last-resort deep, last-resort quick
PROVIDERS = (
    ('anthropic', 'ANTHROPIC_API_KEY', 'TA_CLAUDE_MODEL', 'TA_CLAUDE_QUICK_MODEL', 'claude-sonnet-4-5', 'claude-haiku-4-5'),
    ('xai', 'XAI_API_KEY', 'TA_GROK_MODEL', 'TA_GROK_MODEL', 'grok-4', 'grok-4'),
    ('google', 'GOOGLE_API_KEY', 'TA_GEMINI_MODEL', 'TA_GEMINI_QUICK_MODEL', 'gemini-2.5-pro', 'gemini-2.5-flash'),
    ('openai', 'OPENAI_API_KEY', 'TA_OPENAI_MODEL', 'TA_OPENAI_QUICK_MODEL', 'gpt-5', 'gpt-5-mini'),
)
RATINGS = {'BUY': 'BUY', 'OVERWEIGHT': 'BUY', 'SELL': 'SELL', 'UNDERWEIGHT': 'SELL', 'HOLD': 'HOLD'}


def clip(text, limit):
    """Trim to at most `limit` UTF-8 bytes without splitting a character."""
    text = str(text)
    raw = text.encode('utf-8')
    if len(raw) <= limit:
        return text
    return raw[:max(0, limit - 4)].decode('utf-8', 'ignore').rstrip() + ' …'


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
        'price': (bid + ask) / 2,
        'bid': bid,
        'ask': ask,
        'stamp': stamp,
        'age': age,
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
    """Model per provider. If LOCK_TEST_MODELS is on, force engines_test models."""
    resolved = []
    for provider, key_var, deep_var, quick_var, fb_deep, fb_quick in PROVIDERS:
        if not env(key_var):
            continue

        if LOCK_TEST_MODELS and provider in TEST_MODELS:
            deep = TEST_MODELS[provider]
            quick = TEST_MODELS[provider]
        else:
            native = default_config.get('llm_provider') == provider
            deep = (env(deep_var) or (default_config.get('deep_think_llm') if native else '')
                    or catalog_model(provider, 'deep') or fb_deep)
            quick = (env(quick_var) or (default_config.get('quick_think_llm') if native else '')
                     or catalog_model(provider, 'quick') or fb_quick)

        print(f'provider {provider}: deep={deep} quick={quick}')
        resolved.append((provider, deep, quick))
    return resolved


def side_from_decision(decision, text):
    """Map the TradingAgents rating to BUY/SELL/HOLD. Returns (side, resolved)."""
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


def provider_label(provider: str) -> str:
    return {
        'anthropic': 'Claude',
        'xai': 'Grok',
        'google': 'Gemini',
        'openai': 'OpenAI',
    }.get(provider, provider)


def build_engine_status_text(providers):
    lines = [
        'تست اتصال و سلامت موتورها',
        '━━━━━━━━━━━━━━━━━━',
    ]
    for provider, deep, _quick in providers:
        lines.append(f'✅ {provider_label(provider)} | {deep}')
    lines.append('━━━━━━━━━━━━━━━━━━')
    lines.append('همهٔ موتورهای پیکربندی‌شده آماده‌اند.')
    return '\n'.join(lines)


def build_agents_models_page(providers, chosen, side, score, elapsed, timeframe, plan):
    side_fa = {'BUY': 'خرید', 'SELL': 'فروش', 'HOLD': 'خنثی'}[side]
    lines = [
        f'وضعیت ایجنت‌ها و مدل‌ها | Plan {plan}',
        '━━━━━━━━━━━━━━━━━━',
        '🤖 market: تحلیل روند و مومنتوم قیمت',
        '🤖 news: تحلیل خبر و سنتیمنت بازار',
        '━━━━━━━━━━━━━━━━━━',
    ]
    for provider, deep, _quick in providers:
        mark = '✅' if provider == chosen['provider'] else '▫️'
        lines.append(f"{mark} {provider_label(provider)} | {deep} | آماده")
    lines += [
        '━━━━━━━━━━━━━━━━━━',
        f"Bias نهایی: {side_fa} ({side}) | Score: {score}/100",
        f"موتور اجراشده: {provider_label(chosen['provider'])} | زمان: {chosen['seconds']}s | کل: {elapsed}s | TF: {timeframe}",
    ]
    return '\n'.join(lines)


@contextmanager
def hard_timeout(seconds: int):
    def _handler(signum, frame):
        raise TimeoutError(f'LLM timeout after {seconds}s')

    old = signal.signal(signal.SIGALRM, _handler)
    signal.alarm(max(1, int(seconds)))
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def main():
    if '--test-ntfy' in sys.argv:
        ok = notify('TradingAgents test', '✅ اتصال ntfy برقرار است.', tags='white_check_mark')
        raise SystemExit(0 if ok else 1)

    from tradingagents.default_config import DEFAULT_CONFIG

    # Dedicated engines-test mode: deterministic, one clean notification.
    if '--engines-test' in sys.argv or env('TA_MODE', '').lower() == 'engines_test':
        providers = resolve_models(DEFAULT_CONFIG)
        text = build_engine_status_text(providers)
        notify('وضعیت سلامت موتورها 🔌✅', text, 'default', 'white_check_mark')
        print(text)
        raise SystemExit(0)

    started = time.monotonic()
    asset = env('TA_ASSET', 'GOLD').upper()
    timeframe = env('TA_TIMEFRAME', '30m').lower()
    if asset not in ASSETS:
        raise ValueError(f'Unknown asset {asset}; choose one of ' + ', '.join(ASSETS))
    if timeframe not in TIMEFRAMES:
        raise ValueError(f'Unsupported timeframe {timeframe}; choose 15m, 30m or 60m')
    candidates, label, research_ticker = ASSETS[asset]
    tf_seconds = TIMEFRAMES[timeframe] * 60

    if not any(env(row[1]) for row in PROVIDERS):
        raise RuntimeError('No model API key configured (Claude/Grok/Gemini/OpenAI)')

    # Pre-flight market data check before spending model tokens.
    symbol, quote = first_quote(candidates, timeframe)

    from tradingagents.graph.trading_graph import TradingAgentsGraph

    providers = resolve_models(DEFAULT_CONFIG)
    if not providers:
        raise RuntimeError('No active provider after model resolution')

    today = dt.datetime.now(UTC).date().isoformat()

    failures, state, decision, chosen = [], None, None, None
    for idx, (provider, deep_model, quick_model) in enumerate(providers, start=1):
        if idx > MAX_PROVIDER_ATTEMPTS:
            break
        if time.monotonic() - started > MAX_TOTAL_RUN_SEC:
            failures.append((provider, 'GlobalTimeout'))
            break

        config = DEFAULT_CONFIG.copy()
        config.update(
            llm_provider=provider,
            deep_think_provider=provider,
            quick_think_provider=provider,
            deep_think_llm=deep_model,
            quick_think_llm=quick_model,
            output_language='Persian',
            max_debate_rounds=int(env('TA_DEBATE_ROUNDS', '1')),
            max_risk_discuss_rounds=int(env('TA_RISK_ROUNDS', '1')),
        )

        attempt_started = time.monotonic()
        try:
            graph = TradingAgentsGraph(selected_analysts=['market', 'news'], debug=False, config=config)
            with hard_timeout(PROVIDER_TIMEOUT_SEC):
                state, decision = graph.propagate(research_ticker, today)
            chosen = {
                'provider': provider,
                'model': deep_model,
                'seconds': round(time.monotonic() - attempt_started, 1),
            }
            break
        except Exception as exc:
            failures.append((provider, type(exc).__name__))
            print(f'provider {provider} failed: {type(exc).__name__}: {exc}')
            traceback.print_exc()

    if chosen is None:
        summary = '; '.join(f'{name}: {kind}' for name, kind in failures)
        raise RuntimeError(f'All configured AI providers failed ({summary}). Full reasons are in the Actions log.')

    final_text = ''
    if isinstance(state, dict):
        final_text = str(state.get('final_trade_decision') or '')
    analysis = f"موتور: {chosen['provider']} / {chosen['model']}\nرتبه: {decision}\n{final_text}".strip()
    print(analysis)

    quote = market_data(symbol, timeframe)
    side, resolved = side_from_decision(decision, final_text)
    live = quote['state'] == 'open' and not quote['stale'] and quote['age'] <= tf_seconds * 2

    flags = []
    if not resolved:
        flags.append('رتبهٔ نهایی مبهم بود؛ HOLD اعمال شد')
    if quote['state'] != 'open':
        flags.append(f"بازار بسته/نامشخص: {quote['state']}")
    elif not live:
        flags.append('داده قیمت قدیمی است')
    if quote['bar_lag'] > tf_seconds * 3:
        flags.append('کندل‌ها از قیمت لحظه‌ای عقب‌اند')
    if side == 'BUY' and quote['ema9'] < quote['ema21']:
        flags.append('تعارض BUY با روند EMA')
    if side == 'SELL' and quote['ema9'] > quote['ema21']:
        flags.append('تعارض SELL با روند EMA')
    if quote['atr'] / quote['price'] > 0.008:
        flags.append('نوسان نسبی خیلی بالاست')

    score = max(0, 100 - len(flags))
    rank = ('🥇 GOLD SIGNAL' if score >= 80 else '🟢 SEMI SAFE' if score >= 60
            else '🟡 HIGH CAUTION' if score >= 50 else '🔴 RISKY SIGNAL')
    side_fa = {'BUY': '🟢 BUY', 'SELL': '🔴 SELL', 'HOLD': '🟡 HOLD'}[side]

    if side == 'HOLD':
        levels = (f"💰 Price: {quote['price']:.5f}\n"
                  '🛑 ورود عملی صادر نشد (HOLD).')
    elif live:
        entry = quote['ask'] if side == 'BUY' else quote['bid']
        risk = max(quote['atr'], entry * 0.0005)
        if side == 'BUY':
            sl, tp1, tp2 = entry - risk, entry + 1.5 * risk, entry + 2.5 * risk
        else:
            sl, tp1, tp2 = entry + risk, entry - 1.5 * risk, entry - 2.5 * risk
        levels = (f'💰 Entry {entry:.5f}\n🛑 SL {sl:.5f}\n🥇 TP1 {tp1:.5f}\n🥈 TP2 {tp2:.5f}')
    else:
        levels = '💰 ورود/حدها: بازار بسته یا داده قدیمی.'

    flags_short = ' | '.join(flags[:2]) if flags else 'بدون فلگ قرمز'
    stamp_text = quote['stamp'].strftime('%H:%M:%S UTC')
    spread = quote['ask'] - quote['bid']

    card = (
        f"╔════════ {label} | {symbol} ════════\n"
        f"║ {rank} • Score {score}/100\n"
        f"║ {side_fa} • TF {timeframe} • Plan {PLAN}\n"
        f"║ Tick {stamp_text} • Age {int(quote['age'])}s • {quote['state']}\n"
        f"║ Bid {quote['bid']:.5f} | Ask {quote['ask']:.5f} | Spr {spread:.5f}\n"
        f"╠════════ Plan ════════\n"
        f"{levels}\n"
        f"╠════════ Risk ════════\n"
        f"║ {flags_short}\n"
        f"╠════════ AI ════════\n"
        f"║ {provider_label(chosen['provider'])} / {chosen['model']} ({chosen['seconds']}s)\n"
        f"╚══════════════════════"
    )

    # Page 1: signal only
    sent = notify(
        f"{'🟢' if side == 'BUY' else '🔴' if side == 'SELL' else '🟡'} {asset} {side} {score}/100",
        clip(card, 3800),
        'high' if score < 60 else 'default',
        'warning' if score < 60 else 'chart_with_upwards_trend',
    )
    print(card)

    # Page 2: agents + models + final bias summary
    elapsed = round(time.monotonic() - started, 1)
    page2 = build_agents_models_page(
        providers=providers,
        chosen=chosen,
        side=side,
        score=score,
        elapsed=elapsed,
        timeframe=timeframe,
        plan=PLAN,
    )
    notify('صفحه ۲/۲ | ایجنت‌ها و مدل‌ها', page2, 'default', 'bar_chart')

    print(f'ntfy_sent={sent}')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        notify('🚨 خطای TradingAgents',
               f'تحلیل کامل نشد: {type(exc).__name__}: {clip(exc, 600)}\n'
               'این اعلان سیگنال نیست؛ لاگ Actions را بررسی کنید.',
               'urgent', 'warning')
        raise SystemExit(1)
