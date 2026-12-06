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
    'openai': env('ONE_XAI_BASE_URL'). f'/'.join([env('ONE_XAI_BASE_URL'), '']),
    'xai': env('ONE_XAI_BASE_URL'),
    'anthropic': env('ANTHROPIC_BASE_URL')
}

