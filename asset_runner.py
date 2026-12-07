#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Runs run_signal.py for one asset, or for an asset group one member at a time.
Research/alerts only; never places orders.

Every run sends ntfy messages:
  - market closed  -> skip notice (no model is called)
  - pre-notice     -> optional single ready alert before a multi-timeframe cycle
  - model run      -> run_signal.py
  - final report   -> success/failure + compact manager summary + cost snapshot
  - group          -> one summary notice at the end
"""
import csv
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote as urlquote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from market_hours import forex_session, index_session

GROUPS = {
    'ALL_LIST': ['GOLD', 'XAUT', 'GBPUSD', 'EURUSD', 'NASDAQ', 'DOW',
                 'BTC', 'ETH', 'SOL', 'TRX', 'XRP', 'DOGE', 'ADA'],
    'ALL_CRYPTO': ['BTC', 'ETH', 'SOL', 'TRX', 'XRP', 'DOGE', 'ADA'],
    'ALL_FOREX': ['GOLD', 'XAUT', 'GBPUSD', 'EURUSD', 'NASDAQ', 'DOW'],
}
FOREX_ASSETS = {'GOLD', 'XAUT', 'GBPUSD', 'EURUSD'}
INDEX_ASSETS = {'NASDAQ', 'DOW'}
PRE_NOTICE_SECONDS = int(os.getenv('TA_PRE_NOTICE_SECONDS', '240'))  # 4 minutes
PRE_NOTICE_ENABLED = (os.getenv('TA_ENABLE_PRE_NOTICE', '1') or '1').strip().lower() in ('1', 'true', 'yes')
NO_MODEL_NOTE = 'تحلیل اجرا نشد و هیچ مدلی صدا زده نشد؛ توکنی مصرف نشد.'

# Optional usage CSV path for observed real costs (request_id matched).
# Example: /attachments/1xai-usage-20261026-20261126.csv
USAGE_CSV_PATH = (os.getenv('TA_USAGE_CSV_PATH') or '').strip()

# Cost/budget defaults are estimates and can be overridden from repository vars/secrets.
# Target requested by user:
# - NORMAL around <= 50k toman per run
# - VIP around <= 150k toman per run
USD_TO_TOMAN = float(os.getenv('TA_USD_TO_TOMAN', '85000'))
NORMAL_MIN_USD = float(os.getenv('TA_COST_NORMAL_MIN_USD', '0.20'))
NORMAL_MAX_USD = float(os.getenv('TA_COST_NORMAL_MAX_USD', '0.59'))
VIP_MIN_USD = float(os.getenv('TA_COST_VIP_MIN_USD', '0.70'))
VIP_MAX_USD = float(os.getenv('TA_COST_VIP_MAX_USD', '1.76'))

# Hard cycle budget caps by plan (toman). Used for execution-plan optimization.
MAX_CYCLE_COST_TOMAN = {
    'NORMAL': int(os.getenv('TA_MAX_CYCLE_COST_TOMAN_NORMAL', '50000') or '50000'),
    'VIP': int(os.getenv('TA_MAX_CYCLE_COST_TOMAN_VIP', '150000') or '150000'),
}

# Estimated per-provider per-pass cost (toman). Tuned from real usage and configurable.
EST_CALL_COST_TOMAN = {
    'openai': int(os.getenv('TA_EST_CALL_TMN_OPENAI', '9000') or '9000'),
    'google': int(os.getenv('TA_EST_CALL_TMN_GOOGLE', '7000') or '7000'),
    'anthropic': int(os.getenv('TA_EST_CALL_TMN_ANTHROPIC', '12000') or '12000'),
    'xai': int(os.getenv('TA_EST_CALL_TMN_XAI', '11000') or '11000'),
}

# Self-tuning for EST_CALL_COST_TOMAN from usage CSV (robust median + safety multiplier)
AUTO_TUNE_COSTS = (os.getenv('TA_AUTO_TUNE_COSTS', '1') or '1').strip().lower() in ('1', 'true', 'yes')
AUTO_TUNE_MAX_ROWS = int(os.getenv('TA_TUNE_MAX_ROWS', '20000') or '20000')
AUTO_TUNE_MAX_AGE_DAYS = int(os.getenv('TA_TUNE_MAX_AGE_DAYS', '30') or '30')
AUTO_TUNE_MIN_SAMPLES = int(os.getenv('TA_TUNE_MIN_SAMPLES', '5') or '5')
AUTO_TUNE_SAFETY_MULTIPLIER = float(os.getenv('TA_TUNE_SAFETY_MULTIPLIER', '1.10') or '1.10')
AUTO_TUNE_MIN_TMN = int(os.getenv('TA_TUNE_MIN_TMN', '1000') or '1000')
AUTO_TUNE_MAX_TMN = int(os.getenv('TA_TUNE_MAX_TMN', '40000') or '40000')
AUTO_TUNE_CACHE = None

# Provider priority per plan for optimization when budget cap is tight.
PLAN_PROVIDER_PRIORITY = {
    'NORMAL': ('google', 'openai', 'anthropic', 'xai'),
    'VIP': ('openai', 'google', 'anthropic', 'xai'),
}

# Timeframe priority for cost-down trimming (drop from end first).
TF_PRIORITY = {
    '30m': 100,
    '60m': 95,
    '1h': 95,
    '15m': 90,
    '5m': 85,
    '4h': 80,
    '1d': 75,
}

# Plan based provider throttling to control API spend in real runs.
# NORMAL default: cheap/fast providers only.
PLAN_DEFAULT_PROVIDERS = {
    'NORMAL': ('google', 'openai'),
    'VIP': ('anthropic', 'xai', 'google', 'openai'),
}
PROVIDER_KEY_VARS = {
    'anthropic': 'ANTHROPIC_API_KEY',
    'xai': 'XAI_API_KEY',
    'google': 'GOOGLE_API_KEY',
    'openai': 'OPENAI_API_KEY',
}

# Per-plan model profiles (can be overridden by env vars per provider).
# Override vars:
#  - TA_MODEL_NORMAL_OPENAI_DEEP / TA_MODEL_NORMAL_OPENAI_QUICK
#  - TA_MODEL_NORMAL_GOOGLE_DEEP / TA_MODEL_NORMAL_GOOGLE_QUICK
#  - TA_MODEL_NORMAL_ANTHROPIC_DEEP / TA_MODEL_NORMAL_ANTHROPIC_QUICK
#  - TA_MODEL_NORMAL_XAI_DEEP / TA_MODEL_NORMAL_XAI_QUICK
#  - same pattern with VIP instead of NORMAL
PLAN_MODEL_PROFILES = {
    'NORMAL': {
        'openai': ('gpt-5-mini', 'gpt-5-mini'),
        'google': ('gemini-2.5-flash', 'gemini-2.5-flash'),
        'anthropic': ('claude-haiku-4-5', 'claude-haiku-4-5'),
        'xai': ('grok-4', 'grok-4'),
    },
    'VIP': {
        'openai': ('gpt-5', 'gpt-5-mini'),
        'google': ('gemini-2.5-pro', 'gemini-2.5-flash'),
        'anthropic': ('claude-sonnet-5', 'claude-haiku-4-5'),
        'xai': ('grok-4', 'grok-4'),
    },
}
PROVIDER_MODEL_VARS = {
    'anthropic': ('TA_CLAUDE_MODEL', 'TA_CLAUDE_QUICK_MODEL'),
    'xai': ('TA_GROK_MODEL', 'TA_GROK_MODEL'),
    'google': ('TA_GEMINI_MODEL', 'TA_GEMINI_QUICK_MODEL'),
    'openai': ('TA_OPENAI_MODEL', 'TA_OPENAI_QUICK_MODEL'),
}

BIQUOTE = 'https://biquote.io/api'
TEHRAN = ZoneInfo('Asia/Tehran')
DEFAULT_TIMEFRAMES = ('5m', '30m', '1h', '4h', '1d')
# Optional canonical aliases for engines that use m-based keys.
TIMEFRAME_ALIASES = {
    '1h': '60m',
}

SYMBOL_CANDIDATES = {
    'GOLD': ('XAUUSD',),
    'XAUT': ('XAUTUSDT', 'XAUTUSD'),
    'NASDAQ': ('NAS100', 'USTEC', 'US100', 'NDX'),
    'DOW': ('US30', 'DJ30', 'WS30'),
    'GBPUSD': ('GBPUSD',),
    'EURUSD': ('EURUSD',),
    'BTC': ('BTCUSD',),
    'ETH': ('ETHUSD',),
    'SOL': ('SOLUSD',),
    'TRX': ('TRXUSDT', 'TRXUSD'),
    'XRP': ('XRPUSDT', 'XRPUSD'),
    'DOGE': ('DOGEUSDT', 'DOGEUSD'),
    'ADA': ('ADAUSDT', 'ADAUSD'),
}


def session_open(asset):
    """Returns (is_open, message) for one asset."""
    if asset in FOREX_ASSETS:
        return forex_session()
    if asset in INDEX_ASSETS:
        return index_session()
    return True, 'کریپتو ۲۴ ساعته است؛ بدون گیت بازار.'


def parse_timeframes() -> tuple[list[str], list[str], list[str]]:
    """Return (requested, active, unsupported).

    By default this runner now passes through all requested timeframes.
    Optional canonicalization can map synonyms (e.g. 1h -> 60m).
    """
    raw = (os.getenv('TA_TIMEFRAMES') or '').strip()
    requested = [x.strip().lower() for x in (raw.replace('،', ',').split(',') if raw else DEFAULT_TIMEFRAMES) if x and x.strip()]
    requested = requested or list(DEFAULT_TIMEFRAMES)

    canon = (os.getenv('TA_CANONICALIZE_TIMEFRAMES', '1') or '1').strip().lower() in ('1', 'true', 'yes')

    active = []
    for tf in requested:
        t = TIMEFRAME_ALIASES.get(tf, tf) if canon else tf
        if t not in active:
            active.append(t)

    # pass-through mode: no forced unsupported list in runner
    return requested, active, []


def parse_provider_set(raw: str) -> set[str]:
    values = [x.strip().lower() for x in (raw or '').replace('،', ',').split(',') if x.strip()]
    return {v for v in values if v in PROVIDER_KEY_VARS}


def allowed_providers_for_plan(plan: str) -> set[str]:
    plan = (plan or 'NORMAL').strip().upper()
    override = os.getenv(f'TA_ALLOWED_PROVIDERS_{plan}', '')
    parsed = parse_provider_set(override)
    if parsed:
        return parsed
    return set(PLAN_DEFAULT_PROVIDERS.get(plan, PLAN_DEFAULT_PROVIDERS['NORMAL']))


def sort_providers_by_plan(plan: str, providers: set[str]) -> list[str]:
    p = (plan or 'NORMAL').strip().upper()
    order = PLAN_PROVIDER_PRIORITY.get(p, PLAN_PROVIDER_PRIORITY['NORMAL'])
    rank = {name: i for i, name in enumerate(order)}
    return sorted(list(providers), key=lambda x: rank.get(x, 999))


def sort_timeframes_for_budget(tfs: list[str]) -> list[str]:
    # High priority first, lower goes to tail and can be trimmed first.
    return sorted(list(tfs), key=lambda tf: TF_PRIORITY.get(tf, 50), reverse=True)


def planned_passes_for(plan: str) -> int:
    p = (plan or 'NORMAL').strip().upper()
    passes_default = '1' if p == 'NORMAL' else '2'
    val = (os.getenv('TA_BACKTEST_PASSES') or os.getenv(f'TA_BACKTEST_PASSES_{p}') or passes_default).strip() or passes_default
    return max(1, min(5, int(val)))


def estimate_cycle_cost_toman(tfs: list[str], passes: int, providers: list[str]) -> int:
    if not tfs or not providers or passes <= 0:
        return 0
    per_tf = sum(max(0, EST_CALL_COST_TOMAN.get(p, 10000)) for p in providers)
    return int(len(tfs) * passes * per_tf)


def provider_cost_breakdown_toman(tfs_count: int, passes: int, providers: list[str]) -> dict[str, int]:
    out = {}
    for p in providers:
        out[p] = int(tfs_count * passes * max(0, EST_CALL_COST_TOMAN.get(p, 10000)))
    return out


def optimize_execution_plan(plan: str, requested_tfs: list[str], passes: int, allowed_providers: set[str]) -> tuple[list[str], int, list[str], int, int]:
    """Return (selected_tfs, selected_passes, selected_providers, est_cost, cap).

    Strategy:
      1) Reduce passes down to 1
      2) Reduce provider set (keep cheapest priority first)
      3) Trim lowest-priority timeframes
    """
    p = (plan or 'NORMAL').strip().upper()
    cap = int(MAX_CYCLE_COST_TOMAN.get(p, MAX_CYCLE_COST_TOMAN['NORMAL']))

    selected_tfs = sort_timeframes_for_budget(requested_tfs)
    selected_passes = max(1, int(passes))
    selected_providers = sort_providers_by_plan(p, allowed_providers)

    est = estimate_cycle_cost_toman(selected_tfs, selected_passes, selected_providers)

    while est > cap:
        if selected_passes > 1:
            selected_passes -= 1
            est = estimate_cycle_cost_toman(selected_tfs, selected_passes, selected_providers)
            continue

        if len(selected_providers) > 1:
            selected_providers = selected_providers[:-1]
            est = estimate_cycle_cost_toman(selected_tfs, selected_passes, selected_providers)
            continue

        if len(selected_tfs) > 1:
            selected_tfs = selected_tfs[:-1]
            est = estimate_cycle_cost_toman(selected_tfs, selected_passes, selected_providers)
            continue

        break

    return selected_tfs, selected_passes, selected_providers, est, cap


def apply_provider_policy(base_env: dict, enabled_providers: set[str]) -> dict:
    """Disable providers outside enabled set by removing their API keys from child env."""
    child = dict(base_env)
    for provider, key_var in PROVIDER_KEY_VARS.items():
        if provider not in enabled_providers and key_var in child:
            child.pop(key_var, None)
    return child


def _safe_int(x, default=0):
    try:
        return int(float(str(x).replace(',', '').strip()))
    except Exception:
        return default


def _safe_float(x, default=0.0):
    try:
        return float(str(x).replace(',', '').strip())
    except Exception:
        return default


def parse_csv_time(raw: str):
    text = str(raw or '').strip()
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(text.replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except Exception:
        return None


def tune_est_call_costs_from_usage() -> list[str]:
    """Self-tune per-provider call estimates from usage CSV (once per process)."""
    global AUTO_TUNE_CACHE
    if AUTO_TUNE_CACHE is not None:
        return AUTO_TUNE_CACHE

    lines = []
    if not AUTO_TUNE_COSTS:
        AUTO_TUNE_CACHE = ['• کالیبراسیون هزینه خاموش است (TA_AUTO_TUNE_COSTS=0).']
        return AUTO_TUNE_CACHE

    if not USAGE_CSV_PATH or not os.path.exists(USAGE_CSV_PATH):
        AUTO_TUNE_CACHE = ['• کالیبراسیون انجام نشد: فایل usage CSV در دسترس نیست.']
        return AUTO_TUNE_CACHE

    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=max(1, AUTO_TUNE_MAX_AGE_DAYS))
    samples = {p: [] for p in EST_CALL_COST_TOMAN.keys()}
    seen = 0

    try:
        with open(USAGE_CSV_PATH, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                if seen >= max(100, AUTO_TUNE_MAX_ROWS):
                    break

                provider = (row.get('provider') or '').strip().lower()
                if provider not in samples:
                    continue

                endpoint = (row.get('endpoint') or '').strip().lower()
                model = (row.get('model') or '').strip().lower()
                if '/audio/' in endpoint or 'transcribe' in model or 'tts' in model:
                    continue

                ts = parse_csv_time(row.get('time') or '')
                if ts and ts < cutoff:
                    continue

                status = _safe_int(row.get('status'), 0)
                if status >= 400:
                    continue

                cost = _safe_int(row.get('cost_toman'), 0)
                if cost <= 0:
                    continue

                samples[provider].append(cost)
                seen += 1
    except Exception:
        AUTO_TUNE_CACHE = ['• کالیبراسیون انجام نشد: خطا در خواندن usage CSV.']
        return AUTO_TUNE_CACHE

    changed = 0
    for provider in ('openai', 'google', 'anthropic', 'xai'):
        vals = sorted(samples.get(provider, []))
        n = len(vals)
        if n < max(1, AUTO_TUNE_MIN_SAMPLES):
            lines.append(f'• {provider}: نمونه کافی نیست (n={n}).')
            continue

        mid = n // 2
        med = vals[mid] if n % 2 == 1 else int(round((vals[mid - 1] + vals[mid]) / 2.0))
        i75 = int(round(0.75 * (n - 1)))
        p75 = vals[max(0, min(n - 1, i75))]

        base = max(med, int(round(p75 * 0.9)))
        tuned = int(round(base * max(1.0, AUTO_TUNE_SAFETY_MULTIPLIER)))
        tuned = max(AUTO_TUNE_MIN_TMN, min(AUTO_TUNE_MAX_TMN, tuned))

        old = EST_CALL_COST_TOMAN.get(provider, tuned)
        EST_CALL_COST_TOMAN[provider] = tuned
        if tuned != old:
            changed += 1
        delta = tuned - old
        sign = '+' if delta >= 0 else ''
        lines.append(f'• {provider}: {old:,} → {tuned:,} تومان (n={n}, med={med:,}, p75={p75:,}, Δ={sign}{delta:,})')

    head = f'• کالیبراسیون انجام شد | rows={seen} | providers_changed={changed}'
    AUTO_TUNE_CACHE = [head] + lines
    return AUTO_TUNE_CACHE


def apply_plan_model_profile(base_env: dict, plan: str, providers: list[str]) -> tuple[dict, list[str]]:
    """Apply model profile for selected plan/providers, optionally overriding deep/quick model vars."""
    child = dict(base_env)
    force = (os.getenv('TA_FORCE_PLAN_MODELS', '1') or '1').strip().lower() in ('1', 'true', 'yes')
    if not force:
        return child, ['• پروفایل مدل پلن غیرفعال است (TA_FORCE_PLAN_MODELS=0).']

    p = (plan or 'NORMAL').strip().upper()
    profile = PLAN_MODEL_PROFILES.get(p, PLAN_MODEL_PROFILES['NORMAL'])
    lines = []

    for provider in providers:
        deep_var, quick_var = PROVIDER_MODEL_VARS.get(provider, ('', ''))
        if not deep_var:
            continue

        deep_default, quick_default = profile.get(provider, ('', ''))
        deep_override = (os.getenv(f'TA_MODEL_{p}_{provider.upper()}_DEEP') or '').strip()
        quick_override = (os.getenv(f'TA_MODEL_{p}_{provider.upper()}_QUICK') or '').strip()

        deep = deep_override or deep_default
        quick = quick_override or quick_default or deep

        if deep:
            child[deep_var] = deep
        if quick:
            child[quick_var] = quick

        if deep_var == quick_var:
            lines.append(f'• {provider}: model={child.get(deep_var, "-")}')
        else:
            lines.append(f'• {provider}: deep={child.get(deep_var, "-")} | quick={child.get(quick_var, "-")}')

    if not lines:
        lines = ['• هیچ مدل پلنی اعمال نشد.']
    return child, lines


def build_engine_language_audit(base_env: dict, child_env: dict, selected_providers: list[str], request_ids_count: int) -> str:
    lines = []
    for provider in ('openai', 'google', 'anthropic', 'xai'):
        key_var = PROVIDER_KEY_VARS[provider]
        has_key = bool((base_env.get(key_var) or '').strip())
        state = 'ON' if provider in selected_providers else 'OFF'
        key_state = 'KEY✅' if has_key else 'KEY❌'

        deep_var, quick_var = PROVIDER_MODEL_VARS[provider]
        deep_model = (child_env.get(deep_var) or os.getenv(deep_var) or '-').strip() if deep_var else '-'
        quick_model = (child_env.get(quick_var) or os.getenv(quick_var) or deep_model).strip() if quick_var else deep_model

        if deep_var == quick_var:
            lines.append(f'• {provider}: {state} | {key_state} | model={deep_model}')
        else:
            lines.append(f'• {provider}: {state} | {key_state} | deep={deep_model} | quick={quick_model}')

    lang_keys = ('TA_LANGUAGE', 'TA_REPORT_LANG', 'TA_OUTPUT_LANG', 'TA_PROMPT_LANG')
    lang_pairs = [f'{k}={v}' for k in lang_keys if (v := (os.getenv(k) or '').strip())]
    if lang_pairs:
        lines.append('• language-env: ' + ' | '.join(lang_pairs))
    else:
        lines.append('• language-env: پیش‌فرض فارسی (fa)')

    lines.append(f'• request_ids captured: {request_ids_count}')
    return '🧪 چک نهایی موتور/زبان\n' + '\n'.join(lines)


def notify_ntfy(title, body, priority='default', tag='bell'):
    """Sends an ntfy message. A notification error must not stop the run."""
    try:
        from run_signal import notify
        notify(title, body, priority, tag)
    except Exception as exc:
        print(f'ntfy notice failed: {type(exc).__name__}', flush=True)


def toman(usd):
    return int(round(float(usd) * USD_TO_TOMAN))


def money_line(usd):
    return f'${usd:.3f} (~{toman(usd):,} تومان)'


def _get_json(url):
    req = Request(url, method='GET', headers={
        'Accept': 'application/json',
        'User-Agent': 'TradingAgents-Signal/1.0',
    })
    with urlopen(req, timeout=12) as response:
        return json.loads(response.read().decode('utf-8'))


def extract_request_ids(text: str) -> set[str]:
    return set(re.findall(r'\bgw_[A-Za-z0-9]+\b', str(text or '')))


def load_observed_costs_from_csv(path: str, request_ids: set[str]) -> tuple[dict[str, int], int]:
    provider_costs: dict[str, int] = {}
    total = 0
    if not path or not request_ids:
        return provider_costs, total
    if not os.path.exists(path):
        return provider_costs, total

    try:
        with open(path, 'r', encoding='utf-8', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                rid = (row.get('request_id') or '').strip()
                if rid not in request_ids:
                    continue
                provider = ((row.get('provider') or 'unknown').strip().lower() or 'unknown')
                c = _safe_int(row.get('cost_toman'), 0)
                provider_costs[provider] = provider_costs.get(provider, 0) + c
                total += c
    except Exception:
        return {}, 0

    return provider_costs, total


def parse_inline_observed_costs(text: str) -> tuple[dict[str, int], int]:
    """Fallback parser when usage CSV is not available.

    Looks for lines containing provider names and a toman amount.
    """
    provider_costs: dict[str, int] = {}
    total = 0
    if not text:
        return provider_costs, total

    providers = ('openai', 'google', 'anthropic', 'xai')
    for line in str(text).splitlines():
        raw = line.strip()
        if not raw:
            continue
        low = raw.lower()
        m = re.search(r'([0-9][0-9,]*)\s*تومان', raw)
        if not m:
            # try USD-only fallback
            m_usd = re.search(r'\$\s*([0-9]+(?:\.[0-9]+)?)', raw)
            if not m_usd:
                continue
            amount = int(round(float(m_usd.group(1)) * USD_TO_TOMAN))
        else:
            amount = _safe_int(m.group(1), 0)

        p_found = None
        for p in providers:
            if p in low:
                p_found = p
                break
        if not p_found:
            continue

        provider_costs[p_found] = provider_costs.get(p_found, 0) + amount
        total += amount

    return provider_costs, total


def final_live_line(asset):
    """Fetch a fresh quote at the last moment to reduce distance from live chart."""
    symbols = SYMBOL_CANDIDATES.get(asset, ())
    for symbol in symbols:
        url = BIQUOTE + '/' + urlquote(symbol, safe='')
        try:
            tick = _get_json(url)
            bid = float(tick.get('bid') or 0)
            ask = float(tick.get('ask') or 0)
            if bid <= 0 or ask <= 0 or ask < bid:
                continue
            mid = (bid + ask) / 2.0
            spread = ask - bid
            t = dt.datetime.now(dt.timezone.utc).astimezone(TEHRAN).strftime('%H:%M:%S')
            return (
                f'💹 قیمت نهایی لحظه‌ای ({asset}): {mid:.6f}\n'
                f'↔️ اسپرد لحظه‌ای: {spread:.6f}\n'
                f'🕒 زمان تهران: {t}'
            )
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
            continue
        except Exception:
            continue
    return '💹 قیمت نهایی لحظه‌ای در این لحظه دریافت نشد (بدون توقف اجرا).'


def budget_report(plan, elapsed_sec, minutes):
    """Human-friendly per-run budget/cost snapshot for ntfy."""
    n_mid = (NORMAL_MIN_USD + NORMAL_MAX_USD) / 2.0
    v_mid = (VIP_MIN_USD + VIP_MAX_USD) / 2.0
    selected_mid = n_mid if plan == 'NORMAL' else v_mid

    # If runtime is longer than 2 minutes, increase estimate by up to 15%.
    extra = max(0.0, min(0.15, (elapsed_sec - 120.0) / 1200.0))
    selected_est = selected_mid * (1.0 + extra)

    compact = (os.getenv('TA_COMPACT_REPORT', '1') or '1').strip().lower() in ('1', 'true', 'yes')
    if compact:
        return (
            f'⏱ {elapsed_sec:.1f}s | ⌛ پنجره: {minutes}m | 🧭 پلن: {plan}\n'
            f'💸 تخمینی اجرا: {money_line(selected_est)}\n'
            f'🎯 سقف هدف NORMAL≈۵۰٬۰۰۰ | VIP≈۱۵۰٬۰۰۰ تومان'
        )

    diff_mid = max(0.0, v_mid - n_mid)
    return (
        f'⏱ زمان اجرای همین سیکل: {elapsed_sec:.1f} ثانیه\n'
        f'⌛ پنجره انتظار سیگنال: {minutes} دقیقه\n'
        f'🧭 پلن انتخابی: {plan}\n'
        f'💸 هزینه تخمینی همین اجرا ({plan}): {money_line(selected_est)}\n'
        f'📦 بودجه NORMAL هر اجرا: {money_line(NORMAL_MIN_USD)} تا {money_line(NORMAL_MAX_USD)}\n'
        f'🏆 بودجه VIP هر اجرا: {money_line(VIP_MIN_USD)} تا {money_line(VIP_MAX_USD)}\n'
        f'📊 اختلاف میانگین NORMAL↔VIP: {money_line(diff_mid)}\n'
        f'🎯 سقف هدف NORMAL: حدود ۵۰٬۰۰۰ تومان | سقف هدف VIP: حدود ۱۵۰٬۰۰۰ تومان'
    )


def pre_notice(asset, requested_tfs, active_tfs, unsupported_tfs, plan, selected_providers, passes, est_cost, cap):
    minutes = int(os.getenv('TA_SIGNAL_WINDOW_MINUTES', '30') or '30')
    wait_min = max(1, PRE_NOTICE_SECONDS // 60)
    body = (
        '🚨 آماده‌باش سیگنال چندتایم‌فریم\n\n'
        f'📌 دارایی: {asset}\n'
        f'🧩 درخواست‌شده: {", ".join(requested_tfs)}\n'
        f'✅ اجرا: {", ".join(active_tfs)}\n'
        + (f'⏸ اسکیپ: {", ".join(unsupported_tfs)}\n' if unsupported_tfs else '')
        + f'🔁 تکرار هر تایم‌فریم: {passes}\n'
        + f'🧠 موتورهای فعال {plan}: {", ".join(selected_providers)}\n'
        + f'💰 برآورد چرخه: ~{est_cost:,} تومان | سقف {plan}: {cap:,} تومان\n'
        + f'⏳ حدود {wait_min} دقیقه تا شروع اجرای نهایی\n'
        f'⌛ انتظار دریافت سیگنال: {minutes} دقیقه\n\n'
        '📱 خروجی نهایی خلاصه و مدیریتی ارسال می‌شود.'
    )
    notify_ntfy(f'🚀 شروع سیکل چندتایم‌فریم | {asset}', body, 'high', 'rotating_light')


def parse_engine_decisions(text: str) -> dict[str, tuple[str, str]]:
    """Extract per-engine side and short reason from run_signal output text."""
    out: dict[str, tuple[str, str]] = {}
    for line in str(text or '').splitlines():
        clean = line.strip()
        if not clean:
            continue

        # success pattern extended: ✅ Gemini | model | SELL | 128.3s | reason...
        m = re.search(r'✅\s*([A-Za-z]+)\s*\|\s*[^|]+\|\s*(BUY|SELL|HOLD)\s*\|\s*([^|]+)(?:\|\s*(.+))?$', clean)
        if m:
            engine = m.group(1).strip().title()
            side = m.group(2).strip().upper()
            reason = (m.group(4) or '').strip()
            if not reason:
                m_reason = re.search(r'دلیل\s*[:：]\s*(.+)$', clean)
                reason = m_reason.group(1).strip() if m_reason else 'سیگنال مستقیم'
            reason = re.sub(r'\s+', ' ', reason)
            out[engine] = (side, reason[:80] + ('…' if len(reason) > 80 else ''))
            continue

        # fail pattern: ❌ Claude | PaymentRequiredError: 402 ...
        m2 = re.search(r'❌\s*([A-Za-z]+)\s*\|\s*(.+)$', clean)
        if m2:
            engine = m2.group(1).strip().title()
            reason = m2.group(2).strip()
            reason = re.sub(r'\s+', ' ', reason)
            out[engine] = ('ERR', reason[:80] + ('…' if len(reason) > 80 else ''))

    return out


def summarize_tf_pass(tf: str, p: int, rc: int, txt: str) -> tuple[str, dict[str, tuple[str, str]]]:
    decisions = parse_engine_decisions(txt)
    state = 'OK' if rc == 0 else 'FAIL'
    return f'{tf}#P{p}:{state}', decisions


def run_one_cycle(asset):
    """Runs one asset through run_signal.py across requested timeframes in one cycle."""
    base_env = dict(os.environ, TA_ASSET=asset)
    plan = (base_env.get('TA_PLAN') or 'NORMAL').strip().upper()
    minutes = int(base_env.get('TA_SIGNAL_WINDOW_MINUTES', '30') or '30')

    requested_tfs, active_tfs, unsupported_tfs = parse_timeframes()

    # Runtime self-tuning of per-provider call-cost estimates from usage CSV.
    tuning_lines = tune_est_call_costs_from_usage()

    passes = planned_passes_for(plan)
    allowed = allowed_providers_for_plan(plan)
    selected_tfs, selected_passes, selected_providers, est_cost, cap = optimize_execution_plan(plan, active_tfs, passes, allowed)

    child_env = apply_provider_policy(base_env, set(selected_providers))
    child_env, model_profile_lines = apply_plan_model_profile(child_env, plan, selected_providers)

    # Side-by-side plan estimate card (NORMAL vs VIP)
    normal_tfs, normal_passes, normal_providers, normal_est, normal_cap = optimize_execution_plan(
        'NORMAL',
        active_tfs,
        planned_passes_for('NORMAL'),
        allowed_providers_for_plan('NORMAL'),
    )
    vip_tfs, vip_passes, vip_providers, vip_est, vip_cap = optimize_execution_plan(
        'VIP',
        active_tfs,
        planned_passes_for('VIP'),
        allowed_providers_for_plan('VIP'),
    )

    if PRE_NOTICE_ENABLED and PRE_NOTICE_SECONDS > 0:
        pre_notice(
            asset,
            requested_tfs,
            selected_tfs,
            unsupported_tfs,
            plan,
            selected_providers,
            selected_passes,
            est_cost,
            cap,
        )
        # If run_signal.py supports this flag, it suppresses its own start notice to avoid duplicates.
        child_env['TA_SUPPRESS_START_NOTIFY'] = '1'
        child_env['TA_COMPACT_REPORT'] = child_env.get('TA_COMPACT_REPORT', '1')
        time.sleep(PRE_NOTICE_SECONDS)

    t0 = time.monotonic()
    tf_lines = []
    tf_failed = []
    manager_lines = []

    # aggregate quick engine info per timeframe
    tf_engine_rollup: dict[str, dict[str, int]] = {}
    # aggregate per-engine side and short reason for manager view
    engine_stats: dict[str, dict[str, object]] = {}

    # observed cost helpers
    logs_all: list[str] = []
    request_ids: set[str] = set()

    for tf in selected_tfs:
        pass_labels = []
        tf_engine_rollup[tf] = {}

        for p in range(1, selected_passes + 1):
            env_tf = dict(child_env)
            env_tf['TA_TIMEFRAME'] = tf
            env_tf['TA_TIMEFRAMES_ACTIVE'] = ','.join(selected_tfs)
            env_tf['TA_CYCLE_PASS'] = str(p)
            print(f'=== {asset} @ {tf} pass={p}/{selected_passes} ===', flush=True)

            proc = subprocess.run(
                [sys.executable, 'run_signal.py'],
                env=env_tf,
                capture_output=True,
                text=True,
                errors='ignore',
            )
            txt = (proc.stdout or '') + '\n' + (proc.stderr or '')
            logs_all.append(txt)
            request_ids.update(extract_request_ids(txt))

            pass_label, decisions = summarize_tf_pass(tf, p, proc.returncode, txt)
            pass_labels.append(pass_label)

            if proc.returncode != 0:
                tf_failed.append(f'{tf}#P{p}')

            # Rollup short manager stats: BUY/SELL/HOLD/ERR count per timeframe.
            for engine, (side, reason) in decisions.items():
                key = side if side in ('BUY', 'SELL', 'HOLD') else 'ERR'
                tf_engine_rollup[tf][key] = tf_engine_rollup[tf].get(key, 0) + 1

                if engine not in engine_stats:
                    engine_stats[engine] = {
                        'BUY': 0,
                        'SELL': 0,
                        'HOLD': 0,
                        'ERR': 0,
                        'reason': '',
                        'last_side': 'HOLD',
                    }
                engine_stats[engine][key] = int(engine_stats[engine][key]) + 1
                engine_stats[engine]['last_side'] = side
                if reason:
                    engine_stats[engine]['reason'] = reason

        # short status per timeframe
        ok_count = sum(1 for x in pass_labels if x.endswith(':OK'))
        tf_lines.append(f'✅ {tf}: {ok_count}/{selected_passes} پاس موفق')

        r = tf_engine_rollup[tf]
        manager_lines.append(
            f'🧠 {tf} | BUY:{r.get("BUY", 0)} SELL:{r.get("SELL", 0)} HOLD:{r.get("HOLD", 0)} ERR:{r.get("ERR", 0)}'
        )

    # compact per-engine manager summary
    engine_lines = []
    for engine in sorted(engine_stats.keys()):
        s = engine_stats[engine]
        # majority side excluding ERR, fallback to last_side
        trio = {'BUY': int(s['BUY']), 'SELL': int(s['SELL']), 'HOLD': int(s['HOLD'])}
        majority = max(trio, key=trio.get)
        if trio[majority] == 0:
            majority = str(s.get('last_side') or 'HOLD')
        reason = str(s.get('reason') or 'بدون توضیح کوتاه')
        engine_lines.append(
            f'• {engine}: {majority} | دلیل: {reason}'
        )

    # provider-level signal cost card (estimate)
    provider_costs = provider_cost_breakdown_toman(len(selected_tfs), selected_passes, selected_providers)
    provider_total = sum(provider_costs.values())

    # observed real costs by request_id from usage CSV; fallback to inline log parser
    observed_provider_costs, observed_total = load_observed_costs_from_csv(USAGE_CSV_PATH, request_ids)
    observed_source = 'usage-csv' if observed_total > 0 else ''
    if observed_total <= 0:
        observed_provider_costs, observed_total = parse_inline_observed_costs('\n'.join(logs_all))
        if observed_total > 0:
            observed_source = 'inline-log'

    provider_lines = []
    for p in selected_providers:
        est_val = provider_costs.get(p, 0)
        real_val = observed_provider_costs.get(p, 0)
        if real_val > 0:
            provider_lines.append(f'• {p}: ~{est_val:,} تومان | واقعی ~{real_val:,}')
        else:
            provider_lines.append(f'• {p}: ~{est_val:,} تومان | واقعی n/a')

    elapsed = time.monotonic() - t0
    cost_text = budget_report(plan, elapsed, minutes)
    live_text = final_live_line(asset)

    title = f'✅ گزارش نهایی سیکل | {asset}' if not tf_failed else f'⚠️ گزارش نهایی سیکل | {asset}'
    head = (
        'خروجی چندتایم‌فریم تکمیل شد.\n'
        f'🧩 درخواست‌شده: {", ".join(requested_tfs)}\n'
        f'✅ اجراشده: {", ".join(selected_tfs)}\n'
        + (f'⏸ اسکیپ‌شده: {", ".join(unsupported_tfs)}\n' if unsupported_tfs else '')
        + f'🔁 تکرار هر تایم‌فریم: {selected_passes}\n'
        + f'🧭 پلن: {plan} | 🧠 موتورهای فعال: {", ".join(selected_providers)}\n'
        + f'💰 برآورد اجرای این چرخه: ~{est_cost:,} / سقف: {cap:,} تومان\n'
        + '\n'.join(tf_lines)
    )

    active_real_line = f' | واقعی ~{observed_total:,} تومان' if observed_total > 0 else ' | واقعی n/a'
    plan_card = (
        '💳 کارت هزینه سیگنال (برآورد)\n'
        f'• NORMAL: ~{normal_est:,} / سقف {normal_cap:,} تومان | TF:{len(normal_tfs)} | PASS:{normal_passes} | BOT:{len(normal_providers)}\n'
        f'• VIP: ~{vip_est:,} / سقف {vip_cap:,} تومان | TF:{len(vip_tfs)} | PASS:{vip_passes} | BOT:{len(vip_providers)}\n'
        f'• ACTIVE-{plan}: ~{est_cost:,} تومان{active_real_line}'
    )

    bot_cost_card = '🤖 هزینه هر ربات (اجرای فعلی)\n' + ('\n'.join(provider_lines) if provider_lines else '• بدون ربات فعال')
    bot_cost_card += f'\n• جمع کل ربات‌ها (برآورد): ~{provider_total:,} تومان'
    if observed_total > 0:
        bot_cost_card += f'\n• جمع کل ربات‌ها (واقعی): ~{observed_total:,} تومان ({observed_source})'
    else:
        bot_cost_card += '\n• جمع کل ربات‌ها (واقعی): n/a'

    tune_card = '🛠 خودتنظیم هزینه\n' + '\n'.join(tuning_lines)
    model_card = '🧠 پروفایل مدل‌های پلن\n' + '\n'.join(model_profile_lines)
    audit_card = build_engine_language_audit(base_env, child_env, selected_providers, len(request_ids))

    manager_block = '👔 جمع‌بندی مدیریتی\n' + '\n'.join(manager_lines)
    if engine_lines:
        manager_block += '\n\n🤖 وضعیت ایجنت‌ها\n' + '\n'.join(engine_lines)

    notify_ntfy(
        title,
        head + '\n\n' + plan_card + '\n\n' + bot_cost_card + '\n\n' + tune_card + '\n\n' + model_card + '\n\n' + audit_card + '\n\n' + manager_block + '\n\n' + live_text + '\n\n' + cost_text,
        'default' if not tf_failed else 'high',
        'money_with_wings' if not tf_failed else 'warning',
    )
    return 1 if tf_failed else 0


def main():
    asset = (os.getenv('TA_ASSET') or 'GOLD').strip().upper()

    if asset not in GROUPS:
        is_open, msg = session_open(asset)
        if not is_open:
            print(f'SKIP {asset}: {msg} No model was called.', flush=True)
            notify_ntfy(f'⏸ بازار بسته است | {asset}', msg + '\n' + NO_MODEL_NOTE)
            raise SystemExit(0)
        raise SystemExit(run_one_cycle(asset))

    members = GROUPS[asset]
    status = {m: session_open(m) for m in members}
    open_members = [m for m, (is_open, _) in status.items() if is_open]
    closed_members = [m for m, (is_open, _) in status.items() if not is_open]

    # Fast-stop for pure forex/index basket on weekends/off-hours.
    if asset == 'ALL_FOREX' and not open_members:
        closed_lines = [f'• {m}: {status[m][1]}' for m in closed_members]
        notify_ntfy(
            '⏸ لیست ALL_FOREX فعلاً قابل اجرا نیست',
            'در این بازه، همهٔ نمادهای فارکس/طلا/شاخص بسته‌اند.\n'
            'هیچ تحلیل و هیچ فراخوانی مدل انجام نشد؛ هزینه صفر.\n\n'
            + '\n'.join(closed_lines),
            'default',
            'hourglass',
        )
        print('ALL_FOREX skipped: all members closed.', flush=True)
        raise SystemExit(0)

    # Inform mixed baskets quickly (e.g., ALL_LIST on weekend: crypto open, forex/index closed).
    if closed_members and open_members:
        notify_ntfy(
            f'ℹ️ فیلتر بازار فعال شد | {asset}',
            'بخشی از لیست بسته است و اجرا نمی‌شود؛ فقط نمادهای باز تحلیل می‌شوند.\n\n'
            + '✅ باز: ' + ', '.join(open_members) + '\n'
            + '⏸ بسته: ' + ', '.join(closed_members),
            'default', 'information_source',
        )

    codes, lines = {}, []

    for member in closed_members:
        print(f'SKIP {member}: {status[member][1]}', flush=True)
        codes[member] = 'skipped'
        lines.append(f'⏸ {member}: {status[member][1]}')

    for member in open_members:
        print(f'=== {member} ===', flush=True)
        codes[member] = run_one_cycle(member)
        lines.append(
            f'{"✅" if codes[member] == 0 else "⚠️"} {member}: '
            f'{"سیکل چندتایم‌فریم کامل شد" if codes[member] == 0 else "خطا در تحلیل"}'
        )

    failed = [m for m, c in codes.items() if c not in ('skipped', 0)]
    skipped = [m for m, c in codes.items() if c == 'skipped']
    summary = (
        f'اجرا شدند: {len(codes) - len(skipped) - len(failed)} | '
        f'خطا: {len(failed)} | رد شدند: {len(skipped)} از {len(codes)}'
    )
    notify_ntfy(
        f'📋 خلاصهٔ اجرا | {asset}',
        '\n'.join(lines) + '\n' + summary + ('' if not skipped else '\n' + NO_MODEL_NOTE),
        'high' if failed else 'default',
        'clipboard',
    )
    print(f'{asset}: failed={len(failed)} skipped={len(skipped)} of {len(codes)}', flush=True)
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
