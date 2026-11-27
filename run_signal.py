#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Persian TradingAgents signal adapter. Research/alerts only; never places orders."""
from __future__ import annotations
import os, sys, re, time, traceback, datetime as dt
from urllib.request import Request, urlopen

SERVER = (os.getenv('NTFY_SERVER') or 'https://ntfy.sh').rstrip('/')
TOPIC = os.getenv('NTFY_TOPIC', '').strip()
ASSETS = {
    'GOLD': ('GC=F', 'طلا'),
    'NASDAQ': ('NQ=F', 'نزدک'),
    'DOW': ('YM=F', 'داوجونز'),
    'GBPUSD': ('GBPUSD=X', 'پوند/دلار'),
    'EURUSD': ('EURUSD=X', 'یورو/دلار'),
}
TIMEFRAMES = {'15m': 15, '30m': 30, '60m': 60}
UTC = dt.timezone.utc


def notify(title, body, priority='default', tags=''):
    if not TOPIC:
        print('NTFY_TOPIC is not configured')
        return False
    for attempt in range(3):
        try:
            req = Request(f'{SERVER}/{TOPIC}', data=body.encode('utf-8')[:3900], method='POST')
            req.add_header('Title', title)
            req.add_header('Priority', priority)
            if tags:
                req.add_header('Tags', tags)
            with urlopen(req, timeout=20) as response:
                return 200 <= response.status < 300
        except Exception as exc:
            print(f'ntfy attempt {attempt + 1}: {exc}')
            time.sleep(2)
    return False


def market_data(ticker, timeframe):
    """Use latest 1m quote, and timeframe-resampled bars for ATR/EMA context."""
    import pandas as pd
    import yfinance as yf
    raw = yf.download(ticker, period='7d', interval='1m', progress=False,
                      auto_adjust=False, threads=False)
    if raw is None or raw.empty:
        raise RuntimeError(f'No Yahoo Finance 1m data for {ticker}')
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    raw = raw.dropna(subset=['Close'])
    if raw.empty:
        raise RuntimeError(f'No valid close for {ticker}')
    stamp = raw.index[-1]
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize('UTC')
    stamp = stamp.tz_convert('UTC')
    age = max(0, (dt.datetime.now(UTC) - stamp.to_pydatetime()).total_seconds())
    price = float(raw['Close'].iloc[-1])

    rule = f'{TIMEFRAMES[timeframe]}min'
    bars = raw[['Open', 'High', 'Low', 'Close']].resample(rule).agg(
        {'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last'}).dropna()
    if len(bars) < 3:
        raise RuntimeError(f'Insufficient {timeframe} bars to estimate risk levels')
    close, high, low = bars['Close'].astype(float), bars['High'].astype(float), bars['Low'].astype(float)
    prev = close.shift(1)
    tr = pd.concat([(high-low), (high-prev).abs(), (low-prev).abs()], axis=1).max(axis=1)
    atr = float(tr.tail(14).mean())
    if not atr or atr <= 0:
        atr = float((high-low).tail(5).mean())
    if not atr or atr <= 0:
        raise RuntimeError('ATR could not be calculated; refusing to invent stop/target levels')
    ema9 = float(close.ewm(span=9, adjust=False).mean().iloc[-1])
    ema21 = float(close.ewm(span=21, adjust=False).mean().iloc[-1])
    return {'price': price, 'stamp': stamp, 'age': age, 'atr': atr,
            'ema9': ema9, 'ema21': ema21, 'bars': len(bars)}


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


def side_from_decision(text, quote):
    # Conservative parsing: prefer explicit action in the final decision.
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
    ticker = os.getenv('TA_TICKER', '').strip() or default_ticker
    notify('🔎 شروع تحلیل بازار', f'در حال تحلیل {label} ({ticker}) با افق {timeframe}.', tags='mag')

    # The graph and agent workflow remain the upstream TradingAgents implementation.
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    providers = get_providers()
    if not providers:
        raise RuntimeError('No model API key configured (Claude/Grok/Gemini/OpenAI)')
    # Obtain initial data before spending tokens; final quote is refreshed after analysis.
    market_data(ticker, timeframe)
    failures, state, decision, chosen = [], None, None, None
    for provider, deep_model, quick_model in providers:
        config = DEFAULT_CONFIG.copy()
        config.update(llm_provider=provider, deep_think_provider=provider,
                      quick_think_provider=provider, deep_think_llm=deep_model,
                      quick_think_llm=quick_model, output_language='Persian',
                      max_debate_rounds=int(os.getenv('TA_DEBATE_ROUNDS', '1')),
                      max_risk_rounds=int(os.getenv('TA_RISK_ROUNDS', '1')))
        attempt_started = time.monotonic()
        try:
            graph = TradingAgentsGraph(selected_analysts=['market', 'news'], debug=False, config=config)
            state, decision = graph.propagate(ticker, dt.datetime.now(UTC).date().isoformat())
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
    quote = market_data(ticker, timeframe)
    side = side_from_decision(analysis, quote)
    flags = []
    if quote['age'] > 180:
        flags.append('آخرین کندل قیمت بیش از ۳ دقیقه تأخیر دارد')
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

    if quote['age'] <= 180 and side != 'HOLD':
        entry = quote['price']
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
        f'🚨 {label} | {ticker}\n━━━━━━━━━━━━━━━━━━\n'
        f'{rank}  |  امتیاز: {score}/100\n\n'
        f'🧭 جهت: {side_fa}\n⏱ تایم‌فریم: {timeframe}\n'
        f'🕒 زمان آخرین کندل: {stamp_text}\n📡 عمر داده هنگام دریافت: {int(quote["age"])} ثانیه\n\n'
        f'{levels}\n\n━━━━━━━━━━━━━━━━━━\n🧠 تحلیل TradingAgents\n{analysis[:1500]}\n\n'
        f'🚩 کنترل ریسک ({len(flags)} فلگ قرمز)\n{flags_text}\n\n'
        '⚠️ امتیاز فقط ۱۰۰ منهای تعداد فلگ‌های قرمز است؛ احتمال برد نیست.\n'
        '⚠️ داده Yahoo Finance ممکن است تأخیر داشته باشد.\n'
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
        f'📌 دارایی: {asset} | تایم‌فریم: {timeframe}\n'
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
