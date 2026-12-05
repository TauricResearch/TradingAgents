#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""وصلهٔ ایمن برای run_signal.py (نسخهٔ 9).

استفاده:
    python tools/patch_run_signal.py run_signal.py run_signal.py

هر بخش فقط وقتی اعمال می‌شود که دقیقاً یک بار در فایل ورودی پیدا شود.
اگر یکی پیدا نشد، هیچ فایلی نوشته نمی‌شود و خطا نشان داده می‌شود.
"""
import sys

src_path, dst_path = sys.argv[1], sys.argv[2]
with open(src_path, encoding='utf-8') as fh:
    text = fh.read()

REPLACEMENTS = []

# ۱) امضای notify با پارامتر delay برای زمان‌بندی ntfy
REPLACEMENTS.append((
    "def notify(title, body, priority='default', tags=''):",
    "def notify(title, body, priority='default', tags='', delay=0):",
))
REPLACEMENTS.append((
    "    if tags:\n        payload['tags'] = [t.strip() for t in tags.split(',') if t.strip()]\n",
    "    if delay >= 15:  # ntfy حداقل ۱۰ ثانیه می‌خواهد\n"
    "        payload['delay'] = str(int(time.time() + delay))\n"
    "    if tags:\n        payload['tags'] = [t.strip() for t in tags.split(',') if t.strip()]\n",
))

# ۲) حذف پیام شروع قدیمی (قبل از resolve_models)
REPLACEMENTS.append((
    "    notify('🔎 شروع تحلیل بازار',\n"
    "           f'در حال تحلیل {label} با نماد {symbol} و تایم‌فریم {timeframe}.', tags='mag')\n",
    "",
))

# ۳) پیام شروع با اطلاعات کامل + آمادگی زمان‌بندی‌شده
REPLACEMENTS.append((
    "    providers = resolve_models(DEFAULT_CONFIG)\n",
    "    providers = resolve_models(DEFAULT_CONFIG)\n"
    "    expected = int(env('TA_EXPECTED_SECONDS', '720'))  # زمان تقریبی کل اجرا (ثانیه)\n"
    "    tehran_now = dt.datetime.now(TEHRAN)\n"
    "    eta = (tehran_now + dt.timedelta(seconds=expected)).strftime('%H:%M')\n"
    "    engines = ' → '.join(ENGINE_NAMES[p] for p, _d, _q in providers) or 'هیچ'\n"
    "    notify(f'🚀 شروع تحلیل | {asset}',\n"
    "           f'{BAR}\\n🚀 ربات شروع شد | {label} ({symbol})\\n{BAR}\\n'\n"
    "           f'⏱ تایم‌فریم: {timeframe}\\n'\n"
    "           f'🕒 شروع (تهران): {tehran_now:%H:%M:%S}\\n'\n"
    "           f'🧠 موتورها: {engines}\\n'\n"
    "           f'🧩 Agentها: Market و News\\n'\n"
    "           f'⏳ زمان تقریبی تا سیگنال: حدود {expected // 60} دقیقه (حدود ساعت {eta})\\n{BAR}',\n"
    "           'default', 'rocket')\n"
    "    notify(f'⏳ آمادگی سیگنال | {asset}',\n"
    "           f'{BAR}\\n⏳ تا حدود ۴ دقیقهٔ دیگر سیگنال {label} ({symbol}) منتشر می‌شود.\\n'\n"
    "           f'ساعت تقریبی: {eta}\\n{BAR}',\n"
    "           'high', 'hourglass', delay=max(0, expected - 240))\n",
))

# ۴) حذف اعلان «موتور تحلیل کرد» (فقط لاگ بماند)
REPLACEMENTS.append((
    "        notify(f'✅ {ENGINE_NAMES[provider]} تحلیل کرد | {asset}',\n"
    "               f'مدل: {deep_model}\\nرتبه: {run_decision} ← {run_side}\\nزمان: {seconds} ثانیه',\n"
    "               'default', 'white_check_mark')\n",
    "        print(f'{ENGINE_NAMES[provider]} done: {run_decision} -> {run_side} in {seconds}s')\n",
))

# ۵) کارت اصلی: اول چاپ، بعد ارسال با لاگ نتیجه، و در صورت شکست یک بار نسخهٔ کوتاه
REPLACEMENTS.append((
    "    main_ok = notify(f'{rank} | {asset} | {score}/100', signal,\n"
    "                     'high' if score < 60 else 'default',\n"
    "                     'warning' if score < 60 else 'chart_with_upwards_trend')\n"
    "    if not main_ok:\n"
    "        # پشتیبان: کارت کوتاه که کمتر از سقف ntfy است و حتماً باید برسد\n"
    "        short = (f'{BAR}\\n🚨 {label} | {symbol}\\n{BAR}\\n'\n"
    "                 f'{rank} | امتیاز {score}/100\\n🧭 جهت: {side_fa}\\n'\n"
    "                 f'{levels}\\n{BAR}\\n⚠️ متن کامل ارسال نشد؛ لاگ Actions را ببینید.')\n"
    "        main_ok = notify(f'{rank} | {asset} | {score}/100 (کوتاه)', short, 'high', 'warning')\n"
    "    deliveries = [main_ok]\n"
    "    print(signal)\n",
    "    print(signal)\n"
    "    main_ok = notify(f'{rank} | {asset} | {score}/100', signal,\n"
    "                     'high' if score < 60 else 'default',\n"
    "                     'warning' if score < 60 else 'chart_with_upwards_trend')\n"
    "    print(f'ntfy main card sent: {main_ok}')\n"
    "    if not main_ok:\n"
    "        # notify خودش سه بار تلاش می‌کند؛ این نسخهٔ کوتاه، پشتیبان نهایی است\n"
    "        short = (f'{BAR}\\n🚨 {label} | {symbol}\\n{BAR}\\n'\n"
    "                 f'{rank} | امتیاز {score}/100\\n🧭 جهت: {side_fa}\\n'\n"
    "                 f'{levels}\\n{BAR}\\n⚠️ متن کامل ارسال نشد؛ لاگ Actions را ببینید.')\n"
    "        main_ok = notify(f'{rank} | {asset} | {score}/100 (کوتاه)', short, 'high', 'warning')\n"
    "        print(f'ntfy short card sent: {main_ok}')\n"
    "    deliveries = [main_ok]\n",
))

# ۶) گزارش موتورها فقط در لاگ (ntfy خلاصه بماند)
REPLACEMENTS.append((
    "    notify(f'📊 گزارش اجرای AI | {asset}', provider_report, 'default', 'bar_chart')\n",
    "",
))

for index, (old, new) in enumerate(REPLACEMENTS, start=1):
    count = text.count(old)
    if count != 1:
        sys.stderr.write(f'بخش {index}: {count} بار پیدا شد (باید ۱ باشد). هیچ فایلی نوشته نشد.\n')
        sys.exit(1)
    text = text.replace(old, new)

with open(dst_path, 'w', encoding='utf-8', newline='\n') as fh:
    fh.write(text)
print(f'{len(REPLACEMENTS)} بخش اعمال شد -> {dst_path}')
