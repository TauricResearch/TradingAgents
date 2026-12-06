# positioning.py: COT (CFTC) bias. Retail positioning is a stub until a verified source is set.
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen

# CFTC Disaggregated Futures Only (Socrata id 72hh-3qpy).
# UNVERIFIED: field names must be checked with one real request before enabling.
CFTC_URL = os.getenv('CFTC_URL', 'https://publicreporting.cftc.gov/resource/72hh-3qpy.json')
COT_MARKETS = {'GOLD': 'GOLD - COMMODITY EXCHANGE INC.'}
TA_COT_WEIGHT = float(os.getenv('TA_COT_WEIGHT', '1.0'))              # متوسط
TA_COT_WEIGHT_EVENT = float(os.getenv('TA_COT_WEIGHT_EVENT', '2.0'))  # سنگین در رویداد مهم


def cot_bias(asset):
    """Managed money net change over the last two weekly reports. Returns BUY / SELL / NEUTRAL or None."""
    market = COT_MARKETS.get(asset)
    if not market:
        return None
    query = urlencode({
        '$where': f"market_and_exchange_names='{market}'",
        '$order': 'report_date_as_yyyy_mm_dd DESC',
        '$limit': '2',
    })
    try:
        with urlopen(Request(f'{CFTC_URL}?{query}', headers={'User-Agent': 'TradingAgents'}), timeout=20) as resp:
            rows = json.loads(resp.read().decode('utf-8'))
        if len(rows) < 2:
            return None

        def net(row):
            return float(row['m_money_positions_long_all']) - float(row['m_money_positions_short_all'])

        change = net(rows[0]) - net(rows[1])
    except Exception as exc:
        print(f'COT unavailable: {type(exc).__name__}')
        return None
    if change > 0:
        return 'BUY'
    if change < 0:
        return 'SELL'
    return 'NEUTRAL'


def retail_bias(asset):
    """Stub. Returns None until a verified retail positioning source is configured."""
    return None


def weighted_consensus(rows):
    """rows: list of (bias, weight). Returns score in [-1, +1]."""
    valid = [(b, w) for b, w in rows if b in ('BUY', 'SELL', 'NEUTRAL')]
    total = sum(w for _, w in valid)
    if total == 0:
        return 0.0
    s = sum(w * {'BUY': 1, 'SELL': -1, 'NEUTRAL': 0}[b] for b, w in valid)
    return s / total
