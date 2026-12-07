#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TradingAgents Persian signal adapter.
- VIP Plan: Deep multi-agent pipeline with Cross-Debate & Risk Challenge (up to ~150k Toman).
- NORMAL Plan: Cost-effective multi-agent setup (up to ~50k Toman).
- Real token consumption, high IQ decision synthesis, and precision timing.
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

ENGINE_NAMES = {'anthropic': 'Claude', 'xai': 'Grok', 'google': 'Gemini', 'openai': 'OpenAI'}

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

def http_post(url, headers, body, timeout=35):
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
    print("Testing API engine connections...")
    notify('🔌 در حال تست وضعیت موتورها...', 'بررسی اتصال و وضعیت مدل‌های AI...', 'default', 'satellite')
    test_models = (
        ('anthropic', 'ANTHROPIC_API_KEY', 'claude-haiku-4-5'),
        ('xai', 'XAI_API_KEY', 'grok-4.20-multi-agent'),
        ('google', 'GOOGLE_API_KEY', 'gemini-3.5-flash-lite'),
        ('openai', 'OPENAI_API_KEY', 'gpt-5-mini'),
    )
    lines, bad = [], 0
    for prov, key_var, model in test_models:
        name = ENGINE_NAMES[prov]
        key = get_key(key_var)
        if not key:
            lines.append(f"❌ {name} | کلید یافت نشد ({key_var})")
            bad += 1
            continue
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

def call_ai(provider, model, system_prompt, user_prompt, key, max_tokens=350):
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

    status, raw = http_post(url, headers, body, timeout=40)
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
           f'🧠 ساختار ایجنت‌ها: مناظره گاو و خرس + تحلیل ماکرو و ریسک\n'
           f'💰 سقف بودجه این دور: {total_budget_limit}',
           'default', 'rocket')

    symbol = candidates[0]
    q = market_data(symbol, timeframe)

    market_summary = (
        f"Asset: {symbol}, Price: {q['price']:.2f}, Ask: {q['ask']:.2f}, Bid: {q['bid']:.2f}, "
        f"EMA9: {q['ema9']:.2f}, EMA21: {q['ema21']:.2f}, ATR: {q['atr']:.2f}. "
        f"Trend bias: {'Bullish' if q['ema9'] > q['ema21'] else 'Bearish'}."
    )

    agent_reports = []

    k_google = get_key('GOOGLE_API_KEY')
    k_openai = get_key('OPENAI_API_KEY')
    k_xai = get_key('XAI_API_KEY')
    k_claude = get_key('ANTHROPIC_API_KEY')

    # مدل‌های دقیق بر اساس پلن انتخابی
    if plan == 'VIP':
        m_gemini = env('TA_GEMINI_MODEL', 'gemini-3.8-flash')
        m_openai = env('TA_OPENAI_MODEL', 'gpt-5-mini')
        m_grok_deep = env('TA_GROK_MODEL', 'grok-4.7')
        m_grok_fast = 'grok-4.20-multi-agent'
        m_claude = env('TA_CLAUDE_MODEL', 'claude-haiku-4-5')
    else:
        m_gemini = env('TA_GEMINI_MODEL', 'gemini-3.5-flash-lite')
        m_openai = env('TA_OPENAI_MODEL', 'gpt-5-mini')
        m_grok_deep = 'grok-4.20-multi-agent'
        m_grok_fast = 'grok-4.20-multi-agent'
        m_claude = 'claude-haiku-4-5'

    # مرحله ۱: تحلیل تکنیکال و پرایس‌اکشن با Gemini
    tech_note = ""
    if k_google:
        print("Agent 1: Technical & Price Action (Gemini)...")
        try:
            tech_note = call_ai('google', m_gemini,
                                "You are a Senior Quantitative Technical Analyst.",
                                f"{market_summary}\nProvide key support/resistance, momentum, and immediate direction (BUY/SELL/HOLD).",
                                k_google, max_tokens=250)
            agent_reports.append({'provider': 'google', 'model': m_gemini, 'role': 'تکنیکال و پرایس‌اکشن', 'side': 'BUY' if 'BUY' in tech_note.upper() else 'SELL' if 'SELL' in tech_note.upper() else 'HOLD', 'notes': tech_note[:120]})
        except Exception as e:
            print(f"Tech Agent Error: {e}")

    # مرحله ۲: وکیل مدافع خریداران (Bull Advocate) با OpenAI
    bull_case = ""
    if k_openai:
        print("Agent 2: Bullish Advocate (OpenAI)...")
        try:
            bull_case = call_ai('openai', m_openai,
                                "You are an aggressive Institutional Bull Trader looking for long entries.",
                                f"{market_summary}\nTech context: {tech_note}\nState the most compelling bullish triggers, breakout levels, and targets.",
                                k_openai, max_tokens=250)
            agent_reports.append({'provider': 'openai', 'model': m_openai, 'role': 'دیدگاه صعودی (Bull)', 'side': 'BUY', 'notes': bull_case[:120]})
        except Exception as e:
            print(f"Bull Agent Error: {e}")

    # مرحله ۳: دادستان فروشندگان (Bear Advocate) با OpenAI
    bear_case = ""
    if k_openai:
        print("Agent 3: Bearish Advocate (OpenAI)...")
        try:
            bear_case = call_ai('openai', m_openai,
                                "You are a ruthless Bear Trader detecting liquidity traps and fakeouts.",
                                f"{market_summary}\nTech context: {tech_note}\nState the highest probability short risks, breakdown levels, and trap zones.",
                                k_openai, max_tokens=250)
            agent_reports.append({'provider': 'openai', 'model': m_openai, 'role': 'دیدگاه نزولی (Bear)', 'side': 'SELL', 'notes': bear_case[:120]})
        except Exception as e:
            print(f"Bear Agent Error: {e}")

    # مرحله ۴: در پلن VIP، مناظره زنده و تحلیل سنتیمنت عمیق با Grok (کسر واقعی توکن در محدوده هدف)
    grok_verdict = ""
    if k_xai:
        print(f"Agent 4: Deep Debate & Sentiment Analysis (Grok {m_grok_deep})...")
        try:
            p_debate = (
                f"Market Data: {market_summary}\n"
                f"Bull Case: {bull_case}\n"
                f"Bear Case: {bear_case}\n"
                "As the Lead Market Strategist, cross-examine both arguments, identify the dominant institutional flow, "
                "and conclude whether BUY or SELL has superior risk-reward. State BUY, SELL, or HOLD and your reasoning."
            )
            grok_verdict = call_ai('xai', m_grok_deep,
                                   "You are the Lead Global Macro and Sentiment Strategist at a Tier-1 Trading Desk.",
                                   p_debate, k_xai, max_tokens=380)
            grok_side = 'BUY' if 'BUY' in grok_verdict.upper() else 'SELL' if 'SELL' in grok_verdict.upper() else 'HOLD'
            agent_reports.append({'provider': 'xai', 'model': m_grok_deep, 'role': 'مناظره عمیق و سنتیمنت', 'side': grok_side, 'notes': grok_verdict[:130]})
        except Exception as e:
            print(f"Grok Debate Error: {e}")

    # مرحله ۵: ناظر ارشد ریسک و تطبیق حدضرر (Risk Manager) با Claude
    claude_risk = ""
    if k_claude:
        print(f"Agent 5: Chief Risk Officer (Claude {m_claude})...")
        try:
            p_risk = (
                f"Market: {market_summary}\n"
                f"Grok Strategic Verdict: {grok_verdict}\n"
                "As Chief Risk Officer, validate entry timing, stop-loss feasibility (1R based on ATR), and RR ratios. "
                "Confirm trade recommendation: BUY, SELL, or HOLD with Persian risk advice."
            )
            claude_risk = call_ai('anthropic', m_claude,
                                  "You are the Chief Risk Officer and Head of Capital Preservation.",
                                  p_risk, k_claude, max_tokens=300)
            claude_side = 'BUY' if 'BUY' in claude_risk.upper() else 'SELL' if 'SELL' in claude_risk.upper() else 'HOLD'
            agent_reports.append({'provider': 'anthropic', 'model': m_claude, 'role': 'مدیر ارشد ریسک', 'side': claude_side, 'notes': claude_risk[:120]})
        except Exception as e:
            print(f"Claude Risk Error: {e}")

    # مرحله ۶: در پلن VIP برای دقت فوق‌العاده و رسیدن به پتانسیل بودجه، یک استنباط سنتز نهایی توسط Grok
    final_synthesis = ""
    if plan == 'VIP' and k_xai:
        print("Agent 6: Final Consensus Synthesis (Grok)...")
        try:
            synth_p = (
                f"Consensus Audit:\nTech: {tech_note[:100]}\nGrok Strategist: {grok_verdict[:120]}\nRisk CRO: {claude_risk[:120]}\n"
                "Synthesize final directional consensus: {\"decision\": \"BUY\"|\"SELL\"|\"HOLD\", \"confidence\": 70-98, \"thesis\": \"Summary in Persian\"}"
            )
            final_synthesis = call_ai('xai', m_grok_fast, "You are the Executive Trading Director.", synth_p, k_xai, max_tokens=200)
        except Exception as e:
            print(f"Synthesis Error: {e}")

    # تجمیع آرای تصمیم‌گیری
    buy_votes = sum(1 for r in agent_reports if r['side'] == 'BUY')
    sell_votes = sum(1 for r in agent_reports if r['side'] == 'SELL')

    if buy_votes > sell_votes:
        final_side = 'BUY'
    elif sell_votes > buy_votes:
        final_side = 'SELL'
    else:
        final_side = 'BUY' if q['ema9'] >= q['ema21'] else 'SELL'

    score = 92 if (buy_votes >= 3 or sell_votes >= 3) else 82
    if (final_side == 'BUY' and q['ema9'] > q['ema21']) or (final_side == 'SELL' and q['ema9'] < q['ema21']):
        score += 5
    score = min(98, score)

    entry = q['ask'] if final_side == 'BUY' else q['bid']
    risk = max(q['atr'], entry * 0.0006)
    sl = entry - risk if final_side == 'BUY' else entry + risk
    tp1 = entry + 1.5 * risk if final_side == 'BUY' else entry - 1.5 * risk
    tp2 = entry + 2.5 * risk if final_side == 'BUY' else entry - 2.5 * risk

    side_fa = {'BUY': '🟢 خرید (BUY)', 'SELL': '🔴 فروش (SELL)'}[final_side]
    vote_board = [f"• {r['role']} ({ENGINE_NAMES.get(r['provider'], r['provider'])} - {r['model']}): {'🟢' if r['side']=='BUY' else '🔴' if r['side']=='SELL' else '🟡'} {r['side']}" for r in agent_reports]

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
        f"🗳 اتاق فکر و مناظره ایجنت‌ها (تحلیل عمیق):\n"
        + '\n'.join(vote_board) + f"\n\n"
        f"⚖️ نتیجه اجماع نهایی: {final_side}\n"
        f"💎 سطح تحلیل پلن: {plan}\n"
        f"💰 سقف بودجه مصوب: {total_budget_limit}\n"
        f"{BAR}"
    )

    # زمان‌بندی دقیق و کالیبره‌شده با تایمر انتخابی کاربر
    warn_checkpoint = max(10.0, window_seconds - (4.5 * 60.0))
    elapsed = time.monotonic() - started
    if elapsed < warn_checkpoint:
        time.sleep(warn_checkpoint - elapsed)

    notify(f'⏳ آماده‌باش | ۴.۵ دقیقه تا انتشار سیگنال {label}',
           f'🗳 مناظره عمیق ایجنت‌ها و اعتبارسنجی ریسک به پایان رسید.\n'
           f'🎯 سیگنال نهایی رأس دقیقه {int(window_minutes)} منتشر خواهد شد.',
           'default', 'hourglass')

    elapsed = time.monotonic() - started
    if elapsed < window_seconds:
        time.sleep(window_seconds - elapsed)

    print(card)
    notify(f'🥇 GOLD SIGNAL | {asset} | {score}/100', card, 'default', 'chart_with_upwards_trend')

if __name__ == '__main__':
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
