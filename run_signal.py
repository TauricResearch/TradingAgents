#!/usr/bin/env python3
# TradingAgents Persian signal adapter; research/alerts only, no order execution.
import os, sys, re, time, traceback, datetime as dt
from urllib.request import Request, urlopen
SERVER=(os.getenv('NTFY_SERVER') or 'https://ntfy.sh').rstrip('/')
TOPIC=os.getenv('NTFY_TOPIC','').strip()
ASSETS={'GOLD':('GC=F','طلا'),'NASDAQ':('NQ=F','نزدک'),'DOW':('YM=F','داوجونز'),'GBPUSD':('GBPUSD=X','پوند/دلار'),'EURUSD':('EURUSD=X','یورو/دلار')}
def notify(title,body,priority='default',tags=''):
    if not TOPIC: print('NTFY_TOPIC missing'); return False
    for _ in range(3):
        try:
            r=Request(f'{SERVER}/{TOPIC}',data=body.encode('utf-8')[:3900],method='POST'); r.add_header('Title',title); r.add_header('Priority',priority)
            if tags:r.add_header('Tags',tags)
            with urlopen(r,timeout=20) as x:return 200<=x.status<300
        except Exception as e: print('ntfy:',e);time.sleep(2)
    return False
def market(ticker):
    import yfinance as yf, pandas as pd
    d=yf.download(ticker,period='1d',interval='1m',progress=False,auto_adjust=False,threads=False)
    if d is None or d.empty: raise RuntimeError('Yahoo Finance کندل یک‌دقیقه‌ای برنگرداند')
    if isinstance(d.columns,pd.MultiIndex):d.columns=d.columns.get_level_values(0)
    d=d.dropna(subset=['Close']); row=d.iloc[-1]; stamp=d.index[-1]
    if stamp.tzinfo is None:stamp=stamp.tz_localize('UTC')
    stamp=stamp.tz_convert('UTC'); now=dt.datetime.now(dt.timezone.utc); age=max(0,(now-stamp.to_pydatetime()).total_seconds())
    c=d.Close.astype(float); h=d.High.astype(float); l=d.Low.astype(float); prev=c.shift()
    tr=pd.concat([h-l,(h-prev).abs(),(l-prev).abs()],axis=1).max(axis=1); atr=float(tr.tail(14).mean())
    if not atr or atr<=0:atr=float(row.Close)*.001
    return {'price':float(row.Close),'stamp':stamp,'age':age,'atr':atr,'ema9':float(c.ewm(span=9,adjust=False).mean().iloc[-1]),'ema21':float(c.ewm(span=21,adjust=False).mean().iloc[-1]),'bars':len(d)}
def main():
    if '--test-ntfy' in sys.argv: raise SystemExit(0 if notify('TradingAgents test','✅ اتصال ntfy برقرار است.',tags='white_check_mark') else 1)
    asset=os.getenv('TA_ASSET','GOLD').upper(); tf=os.getenv('TA_TIMEFRAME','30m')
    if asset not in ASSETS: raise ValueError('TA_ASSET نامعتبر است')
    ticker=os.getenv('TA_TICKER') or ASSETS[asset][0]; label=ASSETS[asset][1]
    notify('🔎 شروع تحلیل',f'تحلیل چندعاملی {label} ({ticker}) شروع شد. ⏳',tags='mag')
    from tradingagents.default_config import DEFAULT_CONFIG
    from tradingagents.graph.trading_graph import TradingAgentsGraph
    # Try providers in priority order. A failed provider run is retried from the start on the next configured provider.
    providers=[]
    if os.getenv('ANTHROPIC_API_KEY'): providers.append(('anthropic',os.getenv('TA_CLAUDE_MODEL','claude-sonnet-4-5'),os.getenv('TA_CLAUDE_QUICK_MODEL','claude-sonnet-4-5')))
    if os.getenv('XAI_API_KEY'): providers.append(('xai',os.getenv('TA_GROK_MODEL','grok-4'),os.getenv('TA_GROK_MODEL','grok-4')))
    if os.getenv('GEMINI_API_KEY'): providers.append(('google',os.getenv('TA_GEMINI_MODEL','gemini-2.5-pro'),os.getenv('TA_GEMINI_QUICK_MODEL','gemini-2.5-flash')))
    if os.getenv('OPENAI_API_KEY'): providers.append(('openai',os.getenv('TA_OPENAI_MODEL','gpt-5'),os.getenv('TA_OPENAI_QUICK_MODEL','gpt-5-mini')))
    if not providers: raise RuntimeError('کلید مدل تنظیم نشده؛ حداقل یکی از Claude/Grok/Gemini/OpenAI لازم است')
    market(ticker) # quote at start, informational only
    last_error=None; state=None; decision=None; selected_provider=None
    for provider,deep_model,quick_model in providers:
        cfg=DEFAULT_CONFIG.copy(); cfg.update(llm_provider=provider,deep_think_llm=deep_model,quick_think_llm=quick_model)
        if provider in ('anthropic','google','openai','xai'):
            cfg['deep_think_provider']=provider; cfg['quick_think_provider']=provider
        cfg['output_language']='Persian'; cfg['max_debate_rounds']=int(os.getenv('TA_DEBATE_ROUNDS','1')); cfg['max_risk_rounds']=int(os.getenv('TA_RISK_ROUNDS','1'))
        try:
            graph=TradingAgentsGraph(selected_analysts=['market','news'],debug=False,config=cfg)
            state,decision=graph.propagate(ticker,dt.datetime.now(dt.timezone.utc).date().isoformat())
            selected_provider=provider
            break
        except Exception as exc:
            last_error=exc
            notify('⚠️ تعویض موتور AI',f'موتور {provider} ناموفق شد؛ تلاش با موتور جایگزین بعدی.\n{type(exc).__name__}: {exc}','high','warning')
    if selected_provider is None: raise RuntimeError(f'تمام موتورهای AI ناموفق شدند: {last_error}')
    analysis=f'موتور اجرا: {selected_provider}\n'+str(decision)
    if isinstance(state,dict) and state.get('final_trade_decision'):analysis+='\n'+str(state['final_trade_decision'])
    q=market(ticker) # refresh immediately before composing/publishing
    up=analysis.upper()
    if re.search(r'\b(SELL|SHORT)\b|فروش',up):side='SELL'; fa='🔴 فروش'
    elif re.search(r'\b(BUY|LONG)\b|خرید',up):side='BUY'; fa='🟢 خرید'
    elif re.search(r'\b(HOLD|WAIT|NEUTRAL)\b|انتظار|خنثی',up):side='HOLD'; fa='🟡 خنثی/انتظار'
    else:side='BUY' if q['ema9']>=q['ema21'] else 'SELL'; fa='🟢 خرید' if side=='BUY' else '🔴 فروش'
    flags=[]
    if q['age']>180:flags.append('کندل قیمت بیش از ۳ دقیقه تأخیر دارد')
    if q['bars']<20:flags.append('تعداد کندل‌های دریافتی کم است')
    if side=='BUY' and q['ema9']<q['ema21']:flags.append('تعارض خرید با روند EMA')
    if side=='SELL' and q['ema9']>q['ema21']:flags.append('تعارض فروش با روند EMA')
    if q['atr']/q['price']>.008:flags.append('نوسان نسبی بالا')
    score=max(0,100-len(flags)); rank='🥇 GOLD SIGNAL' if score>=80 else '🟢 SEMI SAFE' if score>=60 else '🟡 HIGH CAUTION' if score>=50 else '🔴 RISKY SIGNAL'
    if q['age']<=180 and side!='HOLD':
        e=q['price']; risk=max(q['atr']*1.2,e*.0005); sl,tp1,tp2=(e+risk,e-risk,e-2*risk) if side=='SELL' else (e-risk,e+risk,e+2*risk)
        levels=f'💰 Entry: {e:.5f}\n🛑 SL: {sl:.5f}\n🥇 TP1: {tp1:.5f}\n🥈 TP2: {tp2:.5f}'
    elif side=='HOLD':levels=f'💰 قیمت مرجع: {q["price"]:.5f}\n🛑 ورود/حدها: جهت قطعی نیست؛ ورود صادر نمی‌شود.'
    else:levels='💰 Entry: قیمت به‌روز تأیید نشد؛ ورود و حدها عمداً درج نشده‌اند.'
    flagtext='\n'.join('🔻 '+x+' (-1)' for x in flags) if flags else '✅ فلگ قرمز شناسایی نشد'
    report=(f'━━━━━━━━━━━━━━━━━━\n🚨 {label} | {ticker}\n━━━━━━━━━━━━━━━━━━\n{rank} | امتیاز {score}/100\n🧭 جهت: {fa}\n⏱ افق درخواستی: {tf}\n🕒 آخرین کندل: {q["stamp"].strftime("%Y-%m-%d %H:%M:%S UTC")}\n📡 عمر داده: {int(q["age"])} ثانیه\n\n{levels}\n\n━━━━━━━━━━━━━━━━━━\n🧠 تحلیل TradingAgents\n{analysis[:1600]}\n\n🚩 کنترل ریسک ({len(flags)} فلگ)\n{flagtext}\n\n⚠️ هر فلگ قرمز یک امتیاز کم می‌کند؛ امتیاز، احتمال برد نیست.\n⚠️ Yahoo Finance ممکن است تأخیردار باشد؛ زمان کندل را بررسی کنید.\n🤖 Powered by TradingAgents | صرفاً پژوهشی')
    notify(f'{rank} {asset} {score}/100',report,'high' if score<60 else 'default','warning' if score<60 else 'chart_with_upwards_trend'); print(report)
if __name__=='__main__':
    try:main()
    except Exception as e:
        traceback.print_exc(); notify('🚨 TradingAgents ERROR',f'تحلیل کامل نشد: {type(e).__name__}: {e}\nاین اعلان سیگنال نیست؛ اجرای workflow را بررسی کنید.','urgent','warning'); raise SystemExit(1)
