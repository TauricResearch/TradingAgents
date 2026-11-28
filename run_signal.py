#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TradingAgents Persian signal adapter. Research/alerts only; never places orders.

Price source: biquote.io public REST API (no key). Tick: /api/{symbol}; bars: /api/{symbol}/ohlc.
No broker login and no MT5 access.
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
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SERVER = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').rstrip('/')
TOPIC = (os.getenv('NTFY_TOPIC') or '').strip()
BIQUOTE = 'https://biquote.io/api'
ASSETS = {
    'GOLD': ('XAUUSD', 'طلا', 'GC=F'),
    'NASDAQ': ('NAS100', 'نزدک', '^IXIC'),
    'DOW': ('US30', 'داوجونز', '^DJI'),
    'GBPUSD': ('GBPUSD', 'پوند/دلار', 'GBPUSD=X'),
    'EURUSD': ('EURUSD', 'یورو/دلار', 'EURUSD=X'),
}
TIMEFRAMES = {'15m': 15, '30m': 30, '60m': 60}
INTERVALS = {'15m': '15m', '30m': '30m', '60m': '1h'}  # biquote interval names
UTC = dt.timezone.utc


def env(name, default=''):
    """GitHub passes empty strings for unset vars; treat them as missing."""
    value = (os.getenv(name) or '').strip()
    return value or default


def notify(title, body, priority='default', tags=''):
    if not TOPIC:
        print('NTFY_TOPIC is not configured')
        return False
    prio = {'min': 1, 'low': 2, 'default': 3, 'high': 4, 'urgent': 5}.get(priority, 3)
    message = body.encode('utf-8')[:3900].decode('utf-8', 'ignore')
    payload = {'topic': TOPIC, 'title': title, 'message': message, 'priority': prio}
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


def _get(path, params=None):
    url = BIQUOTE + path
    if params:
        url += '?' + urlencode(params)
    for attempt in range(3):
        req = Request(url, method='GET', headers={'Accept': 'application/json',
                                                  'User-Agent': 'TradingAgents-Signal/1.0'})
        try:
            with urlopen(req, timeout=20) as response:
                return json.loads(response.read().decode('utf-8'))
        except HTTPError as exc:
            if exc.code in (429, 503) and attempt < 2:
                time.sleep(min(int(exc.headers.get('Retry-After') or 10), 60))
                continue
            raise RuntimeError(f'biquote HTTP {exc.code} on {path}') from exc
        except URLError as exc:
            if attempt < 2:
                time.sleep(3)
                continue
            raise RuntimeError(f'biquote unreachable: {exc.reason}') from exc


def market_data(symbol, timeframe):
    """Latest quote plus closed OHLC bars from biquote.io."""
    import pandas as pd

    tick = _get(f'/{symbol}')
    bid = float(tick.get('bid') or 0)
    ask = float(tick.get('ask') or 0)
    if bid <= 0 or ask <= 0 or ask < bid:
        raise RuntimeError(f'biquote returned invalid bid/ask for {symbol}')
    raw_stamp = tick.get('timestamp')
    if not raw_stamp:
        raise RuntimeError('biquote quote has no timestamp')
    stamp = dt.datetime.fromisoformat(str(raw_stamp).replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    stamp = stamp.astimezone(UTC)
    age = float(tick.get('quoteAgeSeconds') or max(0, (dt.datetime.now(UTC) - stamp).total_seconds()))

    ohlc = _get(f'/{symbol}/ohlc', {'interval': INTERVALS[timeframe], 'limit': 200})
    bars = [b for b in (ohlc.get('bars') or []) if not b.get('isOpen')]
    if len(bars) < 20:
        raise RuntimeError(f'Only {len(bars)} closed bars for {symbol} {timeframe}; at least 20 required')
    frame = pd.DataFrame(bars)
    for col in ('open', 'high', 'low', 'close'):
        frame[col] = pd.to_numeric(frame[col], errors='raise')
    close, high, low = frame['close'], frame['high'], frame['low']
    prev = close.shift(1)
    tr = pd.concat([(high - low), (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    if not atr or atr <= 0:
        raise RuntimeError('Invalid ATR from market data')

    return {
        'price': (bid + ask) / 2, 'bid': bid, 'ask': ask, 'stamp': stamp, 'age': age,
        'state': str(tick.get('marketState') or 'unknown'),
        'atr': atr,
        'ema9': float(close.ewm(span=9, adjust=False).mean().iloc[-1]),
        'ema21': float(close.ewm(span=21, adjust=False).mean().iloc[-1]),
        'bars': len(frame),
        'source': str(tick.get('source') or 'biquote.io'),
        'max_age': TIMEFRAMES[timeframe] * 60 * 2,
    }


def get_providers():
    providers = []
    if env('ANTHROPIC_API_KEY'):
        providers.append(('anthropic', env('TA_CLAUDE_MODEL', 'claude-sonnet-4-5'),
                          env('TA_CLAUDE_QUICK_MODEL', 'claude-haiku-4-5')))
    if env('XAI_API_KEY'):
        providers.append(('xai', env('TA_GROK_MODEL', 'grok-4'), env('TA_GROK_MODEL', 'grok-4')))
    if env('GOOGLE_API_KEY'):
        providers.append(('google', env('TA_GEMINI_MODEL', 'gemini-2.5-pro'),
                          env('TA_GEMINI_QUICK_MODEL', 'gemini-2.5-flash')))
    if env('OPENAI_API_KEY'):
        providers.append(('openai', env('TA_OPENAI_MODEL', 'gpt-5'),
                          env('TA_OPENAI_QUICK_MODEL', 'gpt-5-mini')))
    return providers


def side_from_decision(text, quote, decision_rating=None):
    rating = str(decision_rating or '').strip().upper()
    if rating in ('BUY', 'OVERWEIGHT'):
        return 'BUY'
    if rating in ('SELL', 'UNDERWEIGHT'):
        return 'SELL'
    if rating == 'HOLD':
        return 'HOLD'
    s = text.upper()
    if re.search(r'\b(SELL|SHORT)\b|فروش', s):
        return 'SELL'
    if re.search(r'\b(BUY|LONG)\b|خرید', s):
        return 'BUY'
    if re.search(r'\b(HOLD|WAIT|NEUTRAL)\b|انتظار|خنثی', s):
        return 'HOLD'
    return 'BUY' if quote['ema9'] >= quote['ema21'] else 'SELL'


def main():
    if '--test-ntfy' in sys.argv:
        ok = notify('TradingAgents test', '✅ اتصال ntfy برقرار است.', tags='white_check_mark')
        raise SystemExit(0 if ok else 1)

    started = time.monotonic()
    asset = env('TA_ASSET', 'GOLD').upper()
    timeframe = env('TA_TIMEFRAME', '30m').lower()
    if asset not in ASSETS:
        raise ValueError(f'Unknown asset {asset}; choose one of {", ".join(ASSETS)}')
    if timeframe not in TIMEFRAMES:
        raise ValueError(f'Unsupported timeframe {timeframe}; choose 15m, 30m or 60m')

    default_symbol, label, default_research = ASSETS[asset]
    symbol = env(f'MARKET_SYMBOL_{asset}', default_symbol)
    research_ticker = env('TA_RESEARCH_TICKER', default_research)
    notify('🔎 شروع تحلیل بازار', f'در حال تحلیل {label} با نماد {symbol} و تایم‌فریم {timeframe}.', tags='mag')

    providers = get_providers()
    if not providers:
        raise RuntimeError('No model API key configured (Claude/Grok/Gemini/OpenAI)')

    # Check market data before spending model tokens.
    market_data(symbol, timeframe)

    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    failures, state, decision, chosen = [], None, None, None
    for provider, deep_model, quick_model in providers:
        config = DEFAULT_CONFIG.copy()
        config.update(
            llm_provider=provider, deep_think_provider=provider, quick_think_provider=provider,
            deep_think_llm=deep_model, quick_think_llm=quick_model,
            output_language='Persian',
            max_debate_rounds=int(env('TA_DEBATE_ROUNDS', '1')),
            max_risk_discuss_rounds=int(env('TA_RISK_ROUNDS', '1')),
        )
        attempt_started = time.monotonic()
        try:
            graph = TradingAgentsGraph(selected_analysts=['market', 'news'], debug=False, config=config)
            state, decision = graph.propagate(research_ticker, dt.datetime.now(UTC).date().isoformat())
            chosen = {'provider': provider, 'model': deep_model,
                      'seconds': round(time.monotonic() - attempt_started, 1)}
            break
        except Exception as exc:
            failures.append((provider, f'{type(exc).__name__}: {exc}'))
            print(f'provider {provider} failed: {type(exc).__name__}: {exc}')
            notify('⚠️ جابه‌جایی موتور هوش مصنوعی',
                   f'موتور {provider} اجرا نشد؛ تلاش با موتور بعدی انجام می‌شود.', 'high', 'warning')
    if chosen is None:
        raise RuntimeError('All configured AI providers failed: ' + '; '.join(f'{p} ({e})' for p, e in failures))

    analysis = f"موتور اصلی اجراشده: {chosen['provider']} / {chosen['model']}\n" + str(decision)
    if isinstance(state, dict) and state.get('final_trade_decision'):
        analysis += '\n' + str(state['final_trade_decision'])

    quote = market_data(symbol, timeframe)
    side = side_from_decision(analysis, quote, decision)

    flags = []
    if quote['state'] != 'open':
        flags.append(f'بازار در وضعیت {quote["state"]} است؛ قیمت آخرین معامله است')
    if quote['age'] > quote['max_age']:
        flags.append('داده قیمت قدیمی است')
    if side == 'BUY' and quote['ema9'] < quote['ema21']:
        flags.append('تعارض خرید با روند EMA تایم‌فریم')
    if side == 'SELL' and quote['ema9'] > quote['ema21']:
        flags.append('تعارض فروش با روند EMA تایم‌فریم')
    if quote['atr'] / quote['price'] > 0.008:
        flags.append('نوسان نسبی بسیار بالا')
    score = max(0, 100 - len(flags))
    rank = ('🥇 GOLD SIGNAL' if score >= 80 else '🟢 SEMI SAFE' if score >= 60
            else '🟡 HIGH CAUTION' if score >= 50 else '🔴 RISKY SIGNAL')
    side_fa = {'BUY': '🟢 خرید (BUY)', 'SELL': '🔴 فروش (SELL)',
               'HOLD': '🟡 خنثی/انتظار (HOLD)'}[side]

    if quote['age'] <= quote['max_age'] and quote['state'] == 'open' and side != 'HOLD':
        entry = quote['ask'] if side == 'BUY' else quote['bid']
        # ATR-based risk. TP1=1.5R, TP2=2.5R. A target plan, not a profit guarantee.
        risk = max(quote['atr'] * 1.0, entry * 0.0005)
        if side == 'BUY':
            sl, tp1, tp2 = entry - risk, entry + 1.5 * risk, entry + 2.5 * risk
        else:
            sl, tp1, tp2 = entry + risk, entry - 1.5 * risk, entry - 2.5 * risk
        levels = (f'💰 Entry: {entry:.5f}\n🛑 Stop Loss: {sl:.5f}  |  1R\n'
                  f'🥇 TP1: {tp1:.5f}  |  RR 1:1.5\n🥈 TP2: {tp2:.5f}  |  RR 1:2.5')
    elif side == 'HOLD':
        levels = f'💰 قیمت مرجع: {quote["price"]:.5f}\n🛑 ورود/حدها: جهت خنثی است؛ ورود معاملاتی صادر نمی‌شود.'
    else:
        levels = '💰 قیمت ورود و حدها: به‌علت وضعیت بازار یا قدیمی‌بودن داده، عدد قابل اتکا نیست.'

    flags_text = '\n'.join(f'🔻 {flag} (-1)' for flag in flags) if flags else '✅ فلگ قرمز شناسایی نشد'
    stamp_text = quote['stamp'].strftime('%Y-%m-%d %H:%M:%S UTC')
    signal = (
        '━━━━━━━━━━━━━━━━━━\n'
        f'🚨 {label} | {symbol}\n━━━━━━━━━━━━━━━━━━\n'
        f'{rank}  |  امتیاز: {score}/100\n\n'
        f'🧭 جهت: {side_fa}\n⏱ تایم‌فریم: {timeframe}\n'
        f'🕒 زمان آخرین تیک: {stamp_text}\n📡 عمر داده هنگام دریافت: {int(quote["age"])} ثانیه\n'
        f'🏦 منبع قیمت: {quote["source"]} | Bid: {quote["bid"]:.5f} | Ask: {quote["ask"]:.5f}\n\n'
        f'{levels}\n\n━━━━━━━━━━━━━━━━━━\n🧠 تحلیل TradingAgents\n{analysis[:1500]}\n\n'
        f'🚩 کنترل ریسک ({len(flags)} فلگ قرمز)\n{flags_text}\n\n'
        '⚠️ امتیاز فقط ۱۰۰ منهای تعداد فلگ‌های قرمز است؛ احتمال برد نیست.\n'
        '🤖 Powered by TradingAgents | پژوهشی، بدون اجرای سفارش'
    )
    sent = notify(f'{rank} | {asset} | {score}/100', signal,
                  'high' if score < 60 else 'default',
                  'warning' if score < 60 else 'chart_with_upwards_trend')
    print(signal)

    elapsed = round(time.monotonic() - started, 1)
    attempted = [name for name, _ in failures] + [chosen['provider']]
    provider_report = (
        '━━━━━━━━━━━━━━━━━━\n📊 گزارش عملکرد موتورهای AI و Agentها\n━━━━━━━━━━━━━━━━━━\n'
        f'📌 دارایی: {asset} | نماد: {symbol} | تایم‌فریم: {timeframe}\n'
        f'🏦 منبع قیمت: {quote["source"]}\n'
        f'🧠 موتور موفق: {chosen["provider"]}\n'
        f'🤖 مدل: {chosen["model"]}\n'
        f'⏱ زمان اجرای تحلیل موفق: {chosen["seconds"]} ثانیه\n'
        f'⌛ کل زمان گردش‌کار تا انتشار: {elapsed} ثانیه\n'
        '🧩 Agentهای درخواستی از TradingAgents: Market و News\n'
        f'🔁 ترتیب موتورهای امتحان‌شده: {" → ".join(attempted)}\n'
        f'⚠️ تعداد موتورهای ناموفق پیش از موفقیت: {len(failures)}\n'
        f'📨 تحویل اعلان سیگنال به ntfy: {"موفق" if sent else "ناموفق/نامشخص"}\n'
        '━━━━━━━━━━━━━━━━━━'
    )
    notify(f'📊 گزارش اجرای AI | {asset}', provider_report, 'default', 'bar_chart')
    print('\n' + provider_report)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        traceback.print_exc()
        notify('🚨 خطای TradingAgents',
               f'تحلیل کامل نشد: {type(exc).__name__}: {exc}\nاین اعلان سیگنال نیست؛ لاگ Actions را بررسی کنید.',
               'urgent', 'warning')
        raise SystemExit(1)
