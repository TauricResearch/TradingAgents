#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TradingAgents Persian signal adapter. Research/alerts only; never places orders.

Price source: a market-data REST API you configure (MARKET_DATA_URL + MARKET_DATA_API_KEY).
No broker login, no MT5 access, no Yahoo price fallback.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import time
import traceback
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SERVER = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').rstrip('/')
TOPIC = os.getenv('NTFY_TOPIC', '').strip()
ASSETS = {
    'GOLD': ('XAUUSD', 'طلا', 'GC=F'),
    'NASDAQ': ('NAS100', 'نزدک', '^IXIC'),
    'DOW': ('US30', 'داوجونز', '^DJI'),
    'GBPUSD': ('GBPUSD', 'پوند/دلار', 'GBPUSD=X'),
    'EURUSD': ('EURUSD', 'یورو/دلار', 'EURUSD=X'),
}
TIMEFRAMES = {'15m': 15, '30m': 30, '60m': 60}
UTC = dt.timezone.utc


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


def market_data(symbol, timeframe):
    """Fetch OHLC bars from the market-data REST API configured by secrets.

    Contract: GET {MARKET_DATA_URL}?symbol=...&timeframe=30m&limit=250
    Header: Authorization: Bearer {MARKET_DATA_API_KEY}
    JSON: {"timestamp": "ISO-8601 with timezone", "bid": optional, "ask": optional,
           "source": optional, "bars": [{"time", "open", "high", "low", "close"}, ...]}
    """
    import pandas as pd

    base = os.getenv('MARKET_DATA_URL', '').strip().rstrip('/')
    token = os.getenv('MARKET_DATA_API_KEY', '').strip()
    if not base:
        raise RuntimeError('Market data is not configured. Set MARKET_DATA_URL (variable) and MARKET_DATA_API_KEY (secret).')
    query = urlencode({'symbol': symbol, 'timeframe': timeframe, 'limit': 250})
    req = Request(f'{base}?{query}', method='GET', headers={
        'Accept': 'application/json',
        'Authorization': f'Bearer {token}',
        'User-Agent': 'TradingAgents-Signal/1.0',
    })
    with urlopen(req, timeout=20) as response:
        payload = json.loads(response.read().decode('utf-8'))

    bars = payload.get('bars') or []
    if len(bars) < 20:
        raise RuntimeError(f'Only {len(bars)} bars received; at least 20 required')
    frame = pd.DataFrame(bars)
    for col in ('open', 'high', 'low', 'close'):
        frame[col] = pd.to_numeric(frame[col], errors='raise')
    close, high, low = frame['close'], frame['high'], frame['low']
    prev = close.shift(1)
    tr = pd.concat([(high - low), (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    if not atr or atr <= 0:
        raise RuntimeError('Invalid ATR from market data')

    last = float(close.iloc[-1])
    bid = float(payload.get('bid', last))
    ask = float(payload.get('ask', last))
    if bid <= 0 or ask <= 0 or ask < bid:
        raise RuntimeError('Market data returned invalid bid/ask')

    raw_stamp = payload.get('timestamp')
    if not raw_stamp:
        raise RuntimeError('Market data has no timestamp')
    stamp = dt.datetime.fromisoformat(str(raw_stamp).replace('Z', '+00:00'))
    if stamp.tzinfo is None:
        raise RuntimeError('Market data timestamp must include timezone (prefer UTC)')
    stamp = stamp.astimezone(UTC)
    age = max(0, (dt.datetime.now(UTC) - stamp).total_seconds())

    return {
        'price': (bid + ask) / 2, 'bid': bid, 'ask': ask, 'stamp': stamp, 'age': age,
        'atr': atr,
        'ema9': float(close.ewm(span=9, adjust=False).mean().iloc[-1]),
        'ema21': float(close.ewm(span=21, adjust=False).mean().iloc[-1]),
        'bars': len(frame),
        'source': str(payload.get('source') or 'Market data API'),
        'max_age': TIMEFRAMES[timeframe] * 60 * 2,
    }


def get_providers():
    providers = []
    if os.getenv('ANTHROPIC_API_KEY'):
        providers.append(('anthropic', os.getenv('TA_CLAUDE_MODEL', 'claude-sonnet-4-5'),
                          os.getenv('TA_CLAUDE_QUICK_MODEL', 'claude-sonnet-4-5')))
    if os.getenv('XAI_API_KEY'):
        providers.append(('xai', os.getenv('TA_GROK_MODEL', 'grok-4'), os.getenv('TA_GROK_MODEL', 'grok-4')))
    if os.getenv('GOOGLE_API_KEY'):
        providers.append(('google', os.getenv('TA_GEMINI_MODEL', 'gemini-2.5-pro'),
                          os.getenv('TA_GEMINI_QUICK_MODEL', 'gemini-2.5-flash')))
    if os.getenv('OPENAI_API_KEY'):
        providers.append(('openai', os.getenv('TA_OPENAI_MODEL', 'gpt-5'),
                          os.getenv('TA_OPENAI_QUICK_MODEL', 'gpt-5-mini')))
    return providers


def side_from_decision(text, quote, decision_rating=None):
    # TradingAgents returns a 5-tier rating (Buy/Overweight/Hold/Underweight/Sell) or REVIEW.
    rating = str(decision_rating or '').strip().upper()
    if rating in ('BUY', 'OVERWEIGHT'):
        return 'BUY'
    if rating in ('SELL', 'UNDERWEIGHT'):
        return 'SELL'
    if rating == 'HOLD':
        return 'HOLD'
    # Fallback (REVIEW/unknown): parse text, then EMA trend.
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
    asset = os.getenv('TA_ASSET', 'GOLD').upper()
    timeframe = os.getenv('TA_TIMEFRAME', '30m').lower()
    if asset not in ASSETS:
        raise ValueError(f'Unknown asset {asset}; choose one of {", ".join(ASSETS)}')
    if timeframe not in TIMEFRAMES:
        raise ValueError(f'Unsupported timeframe {timeframe}; choose 15m, 30m or 60m')

    symbol, label, default_research = ASSETS[asset]
    research_ticker = os.getenv('TA_RESEARCH_TICKER', '').strip() or default_research
    notify('🔎 شروع تحلیل بازار', f'در حال تحلیل {label} با نماد {symbol} و تایم‌فریم {timeframe}.', tags='mag')

    # Upstream TradingAgents graph and agents, unchanged.
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    providers = get_providers()
    if not providers:
        raise RuntimeError('No model API key configured (Claude/Grok/Gemini/OpenAI)')

    # Check market data before spending model tokens.
    market_data(symbol, timeframe)

    failures, state, decision, chosen = [], None, None, None
    for provider, deep_model, quick_model in providers:
        config = DEFAULT_CONFIG.copy()
        config.update(
            llm_provider=provider, deep_think_provider=provider, quick_think_provider=provider,
            deep_think_llm=deep_model, quick_think_llm=quick_model,
            output_language='Persian',
            max_debate_rounds=int(os.getenv('TA_DEBATE_ROUNDS', '1')),
            max_risk_discuss_rounds=int(os.getenv('TA_RISK_ROUNDS', '1')),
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
            notify('⚠️ جابه‌جایی موتور هوش مصنوعی',
                   f'موتور {provider} اجرا نشد؛ تلاش با موتور بعدی انجام می‌شود.',
                   'high', 'warning')
    if chosen is None:
        raise RuntimeError('All configured AI providers failed: ' + '; '.join(x[0] for x in failures))

    analysis = f"موتور اصلی اجراشده: {chosen['provider']} / {chosen['model']}\n" + str(decision)
    if isinstance(state, dict) and state.get('final_trade_decision'):
        analysis += '\n' + str(state['final_trade_decision'])

    # Refresh the price only after analysis, right before building the signal.
    quote = market_data(symbol, timeframe)
    side = side_from_decision(analysis, quote, decision)

    flags = []
    if quote['age'] > quote['max_age']:
        flags.append('داده قیمت قدیمی است')
    if quote['bars'] < 14:
        flags.append('تعداد کندل‌های تایم‌فریم برای ATR/EMA کافی نیست')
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

    if quote['age'] <= quote['max_age'] and side != 'HOLD':
        entry = quote['ask'] if side == 'BUY' else quote['bid']
        # ATR-based risk. TP1=1.5R, TP2=2.5R. This is a target plan, not a profit guarantee.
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
        levels = '💰 قیمت ورود و حدها: به‌علت قدیمی‌بودن داده، عدد قابل اتکا نیست؛ سیگنال جهت‌دار با هشدار صادر شده است.'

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
