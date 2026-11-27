#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Persian TradingAgents signal adapter. Research/alerts only; never places orders."""
from __future__ import annotations
import os, sys, re, time, json, traceback, datetime as dt
from urllib.request import Request, urlopen
from urllib.parse import urlencode

SERVER = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').rstrip('/')
TOPIC = os.getenv('NTFY_TOPIC', '').strip()
ASSETS = {
    'GOLD': ('XAUUSD', 'طلا'),
    'NASDAQ': ('NAS100', 'نزدک'),
    'DOW': ('US30', 'داوجونز'),
    'GBPUSD': ('GBPUSD', 'پوند/دلار'),
    'EURUSD': ('EURUSD', 'یورو/دلار'),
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


def _get_json(url, token=''):
    headers = {'Accept': 'application/json', 'User-Agent': 'TradingAgents-MT5-Bridge/1.0'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    req = Request(url, headers=headers, method='GET')
    with urlopen(req, timeout=20) as response:
        if response.status != 200:
            raise RuntimeError(f'MT5 bridge HTTP {response.status}')
        return json.loads(response.read().decode('utf-8'))


def _mt5_sources():
    # Each URL must point to a user-controlled, authenticated bridge connected to an MT5 terminal.
    # GitHub-hosted runners cannot directly read a desktop MT5 terminal.
    sources = []
    for name, url_var, token_var in (
        ('Sarmaye Gozare Bartar', 'MT5_PRIMARY_URL', 'MT5_PRIMARY_TOKEN'),
        ('Alpari', 'MT5_ALPARI_URL', 'MT5_ALPARI_TOKEN'),
        ('LiteFinance', 'MT5_LITEFINANCE_URL', 'MT5_LITEFINANCE_TOKEN'),
    ):
        url = os.getenv(url_var, '').strip().rstrip('/')
        if url:
            sources.append((name, url, os.getenv(token_var, '').strip()))
    return sources


def _mt5_market_data(symbol, timeframe):
    """Fetch bid/ask and timeframe bars from authenticated MT5 HTTP bridge endpoints.

    Bridge contract: GET {BASE_URL}/market-data?symbol=...&timeframe=15m&limit=250
    JSON: {"symbol":"XAUUSD","bid":...,"ask":...,"timestamp":"ISO-8601",
           "bars":[{"time":"ISO-8601","open":...,"high":...,"low":...,"close":...}, ...]}
    """
    import pandas as pd
    sources = _mt5_sources()
    if not sources:
        raise RuntimeError('MT5 data bridge is not configured. Set MT5_PRIMARY_URL and MT5_PRIMARY_TOKEN; optional failovers: MT5_ALPARI_URL / MT5_LITEFINANCE_URL.')
    errors = []
    for source_name, base_url, token in sources:
        try:
            query = urlencode({'symbol': symbol, 'timeframe': timeframe, 'limit': 250})
            payload = _get_json(f'{base_url}/market-data?{query}', token)
            bid, ask = float(payload['bid']), float(payload['ask'])
            if bid <= 0 or ask <= 0 or ask < bid:
                raise RuntimeError('Bridge returned invalid bid/ask')
            stamp = dt.datetime.fromisoformat(str(payload['timestamp']).replace('Z', '+00:00'))
            if stamp.tzinfo is None:
                raise RuntimeError('Bridge timestamp must include timezone (prefer UTC)')
            stamp = stamp.astimezone(UTC)
            now = dt.datetime.now(UTC)
            age = max(0, (now - stamp).total_seconds())
            bars = payload.get('bars') or []
            if len(bars) < 20:
                raise RuntimeError(f'Only {len(bars)} bars received; at least 20 required')
            frame = pd.DataFrame(bars)
            for col in ('open', 'high', 'low', 'close'):
                frame[col] = pd.to_numeric(frame[col], errors='raise')
            close, high, low = frame['close'], frame['high'], frame['low']
            prev = close.shift(1)
            tr = pd.concat([(high-low), (high-prev).abs(), (low-prev).abs()], axis=1).max(axis=1)
            atr = float(tr.tail(14).mean())
            if not atr or atr <= 0:
                raise RuntimeError('Invalid ATR from MT5 bars')
            ema9 = float(close.ewm(span=9, adjust=False).mean().iloc[-1])
            ema21 = float(close.ewm(span=21, adjust=False).mean().iloc[-1])
            return {'price': (bid + ask) / 2, 'bid': bid, 'ask': ask,
                    'stamp': stamp, 'age': age, 'atr': atr, 'ema9': ema9,
                    'ema21': ema21, 'bars': len(frame), 'source': source_name,
                    'max_age': 180, 'fallback': False}
        except Exception as exc:
            errors.append(f'{source_name}: {type(exc).__name__}: {exc}')
    raise RuntimeError('All configured MT5 data sources failed: ' + ' | '.join(errors))


def _yahoo_market_data(ticker, timeframe):
    """Fallback when no MT5 bridge is reachable (GitHub runners cannot read a desktop MT5)."""
    import pandas as pd
    import yfinance as yf
    minutes = TIMEFRAMES[timeframe]
    period = '10d' if minutes == 60 else '5d'
    frame = yf.Ticker(ticker).history(period=period, interval=f'{minutes}m', auto_adjust=False)
    frame = frame.rename(columns=str.lower).dropna(subset=['open', 'high', 'low', 'close'])
    if len(frame) < 20:
        raise RuntimeError(f'Yahoo returned only {len(frame)} bars for {ticker}')
    close, high, low = frame['close'], frame['high'], frame['low']
    prev = close.shift(1)
    tr = pd.concat([(high - low), (high - prev).abs(), (low - prev).abs()], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    if not atr or atr <= 0:
        raise RuntimeError('Invalid ATR from Yahoo bars')
    stamp = frame.index[-1].to_pydatetime()
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=UTC)
    stamp = stamp.astimezone(UTC)
    age = max(0, (dt.datetime.now(UTC) - stamp).total_seconds())
    price = float(close.iloc[-1])
    return {'price': price, 'bid': price, 'ask': price, 'stamp': stamp, 'age': age,
            'atr': atr, 'ema9': float(close.ewm(span=9, adjust=False).mean().iloc[-1]),
            'ema21': float(close.ewm(span=21, adjust=False).mean().iloc[-1]),
            'bars': len(frame), 'source': f'Yahoo Finance ({ticker}) - fallback',
            'max_age': minutes * 60 + 1200, 'fallback': True}


def market_data(symbol, timeframe, fallback_ticker=None):
    """MT5 bridge first; if not configured or failing, fall back to Yahoo Finance."""
    try:
        return _mt5_market_data(symbol, timeframe)
    except Exception as exc:
        print(f'MT5 unavailable: {exc}')
        if not fallback_ticker:
            raise
        return _yahoo_market_data(fallback_ticker, timeframe)


def get_providers():
    providers = []
    if os.getenv('ANTHROPIC_API_KEY'):
        providers.append(('anthropic', os.getenv('TA_CLAUDE_MODEL', 'claude-sonnet-4-5'),
                          os.getenv('TA_CLAUDE_QUICK_MODEL', 'claude-sonnet-4-5')))
    if os.getenv('XAI_API_KEY'):
        providers.append(('xai', os.getenv('TA_GROK_MODEL', 'grok-4'), os.getenv('TA_GROK_MODEL', 'grok-4')))
    if os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY'):
        providers.append(('google', os.getenv('TA_GEMINI_MODEL', 'gemini-2.5-pro'),
                          os.getenv('TA_GEMINI_QUICK_MODEL', 'gemini-2.5-flash')))
    if os.getenv('OPENAI_API_KEY'):
        providers.append(('openai', os.getenv('TA_OPENAI_MODEL', 'gpt-5'),
                          os.getenv('TA_OPENAI_QUICK_MODEL', 'gpt-5-mini')))
    return providers


def side_from_decision(text, quote, decision_rating=None):
    # TradingAgents v0.7 returns a 5-tier rating (Buy/Overweight/Hold/Underweight/Sell) or REVIEW.
    rating = str(decision_rating or '').strip().upper()
    if rating in ('BUY', 'OVERWEIGHT'):
        return 'BUY'
    if rating in ('SELL', 'UNDERWEIGHT'):
        return 'SELL'
    if rating == 'HOLD':
        return 'HOLD'
    # Fallback (REVIEW/unknown): parse text, then EMA trend.
    s = text.upper()
    if re.search(r'\b(SELL|SHORT)\b|\bفروش\b', s):
        return 'SELL'
    if re.search(r'\b(BUY|LONG)\b|\bخرید\b', s):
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
    default_ticker, label = ASSETS[asset]
    # MT5 broker symbol can be customized per account (suffixes such as .m / _pro).
    mt5_symbol = os.getenv(f'MT5_SYMBOL_{asset}', '').strip() or default_ticker
    # Keep upstream TradingAgents' expected research ticker separate from the executable MT5 quote symbol.
    research_tickers = {'GOLD': 'GC=F', 'NASDAQ': '^IXIC', 'DOW': '^DJI', 'GBPUSD': 'GBPUSD=X', 'EURUSD': 'EURUSD=X'}
    research_ticker = os.getenv('TA_RESEARCH_TICKER', '').strip() or research_tickers[asset]
    notify('🔎 شروع تحلیل بازار', f'در حال تحلیل {label} با نماد بروکر {mt5_symbol} و افق {timeframe}.', tags='mag')

    # The graph and agent workflow remain the upstream TradingAgents implementation.
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    providers = get_providers()
    if not providers:
        raise RuntimeError('No model API key configured (Claude/Grok/Gemini/OpenAI)')
    # Obtain initial data before spending tokens; final quote is refreshed after analysis.
    market_data(mt5_symbol, timeframe, research_ticker)
    failures, state, decision, chosen = [], None, None, None
    for provider, deep_model, quick_model in providers:
        config = DEFAULT_CONFIG.copy()
        config.update(llm_provider=provider, deep_think_provider=provider,
                      quick_think_provider=provider, deep_think_llm=deep_model,
                      quick_think_llm=quick_model, output_language='Persian',
                      max_debate_rounds=int(os.getenv('TA_DEBATE_ROUNDS', '1')),
                      max_risk_discuss_rounds=int(os.getenv('TA_RISK_ROUNDS', '1')))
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

    # Critical: refresh market price only after analysis, immediately before signal construction.
    quote = market_data(mt5_symbol, timeframe, research_ticker)
    side = side_from_decision(analysis, quote, decision)
    flags = []
    if quote['fallback']:
        flags.append('پل MT5 در دسترس نیست؛ قیمت از Yahoo Finance است و با بروکر تفاوت دارد')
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
        # ATR-based risk; TP1=1.5R and TP2=2.5R. This is a target plan, not a profit guarantee.
        risk = max(quote['atr'] * 1.0, entry * 0.0005)
        if side == 'BUY':
            sl, tp1, tp2 = entry-risk, entry+1.5*risk, entry+2.5*risk
        else:
            sl, tp1, tp2 = entry+risk, entry-1.5*risk, entry-2.5*risk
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
        f'🚨 {label} | {mt5_symbol}\n━━━━━━━━━━━━━━━━━━\n'
        f'{rank}  |  امتیاز: {score}/100\n\n'
        f'🧭 جهت: {side_fa}\n⏱ تایم‌فریم: {timeframe}\n'
        f'🕒 زمان آخرین تیک: {stamp_text}\n📡 عمر داده هنگام دریافت: {int(quote["age"])} ثانیه\n🏦 منبع قیمت: {quote["source"]} | Bid: {quote["bid"]:.5f} | Ask: {quote["ask"]:.5f}\n\n'
        f'{levels}\n\n━━━━━━━━━━━━━━━━━━\n🧠 تحلیل TradingAgents\n{analysis[:1500]}\n\n'
        f'🚩 کنترل ریسک ({len(flags)} فلگ قرمز)\n{flags_text}\n\n'
        '⚠️ امتیاز فقط ۱۰۰ منهای تعداد فلگ‌های قرمز است؛ احتمال برد نیست.\n'
        f'⚠️ منبع قیمت: {quote["source"]}؛ اختلاف اسپرد و اجرای واقعی بروکر ممکن است وجود داشته باشد.\n'
        '🤖 Powered by TradingAgents | پژوهشی، بدون اجرای سفارش'
    )
    sent = notify(f'{rank} | {asset} | {score}/100', signal,
                  'high' if score < 60 else 'default',
                  'warning' if score < 60 else 'chart_with_upwards_trend')
    print(signal)

    # Separate follow-up notification: only report what this workflow actually ran.
    elapsed = round(time.monotonic() - started, 1)
    attempted = [name for name, _ in failures] + [chosen['provider']]
    provider_report = (
        '━━━━━━━━━━━━━━━━━━\n📊 گزارش عملکرد موتورهای AI و Agentها\n━━━━━━━━━━━━━━━━━━\n'
        f'📌 دارایی: {asset} | نماد MT5: {mt5_symbol} | تایم‌فریم: {timeframe}\n'
        f'🏦 منبع قیمت: {quote["source"]}\n'
        f'🧠 موتور موفق: {chosen["provider"]}\n'
        f'🤖 مدل: {chosen["model"]}\n'
        f'⏱ زمان اجرای تحلیل موفق: {chosen["seconds"]} ثانیه\n'
        f'⌛ کل زمان گردش‌کار تا انتشار: {elapsed} ثانیه\n'
        f'🧩 Agentهای درخواستی از TradingAgents: Market و News\n'
        f'🔁 ترتیب موتورهای امتحان‌شده: {" → ".join(attempted)}\n'
        f'⚠️ تعداد موتورهای ناموفق پیش از موفقیت: {len(failures)}\n'
        f'📨 تحویل اعلان سیگنال به ntfy: {"موفق" if sent else "ناموفق/نامشخص"}\n'
        'ℹ️ این نسخه فقط موتور نهایی موفق و Agentهای درخواستی را گزارش می‌کند؛ '
        'آمار جداگانه عملکرد تک‌تک Agentهای داخلی، بدون instrument کردن لاگ‌های داخلی upstream قابل ادعا نیست.\n'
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
