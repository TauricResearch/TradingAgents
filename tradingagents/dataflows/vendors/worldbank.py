"""Vietnamese macro series from the World Bank's World Development Indicators.

Viet Nam's statistics office and central bank publish no API, so the free World
Bank API (no key) is the steady machine-readable source for the country's
inflation, growth, rates, external balance and money. The series are annual:
they give the backdrop (last year's inflation and growth, the trend in rates
and credit), not the month's print. FRED stays the source for the global
series (Fed funds, Treasury yields, the dollar) that move Vietnamese flows.

Aliases start with ``vn_`` (``vn_cpi``, ``vn_gdp_growth``, ``vn_lending_rate``);
``WB:<indicator id>`` reads any WDI indicator for Viet Nam. Anything else is
reported as no data without a request, so a chain of ``fred,worldbank`` serves
US and euro-area aliases from FRED and Vietnamese ones from here.

Point in time: the WDI gives one value per year with no publication date. A
country's annual figures reach the WDI in the first half of the following year,
so a year is served once the run is dated 1 July of the next year or later, and
the report says so. A live run reads what the WDI holds today.
"""

from __future__ import annotations

import logging
from datetime import date, datetime

import requests

from tradingagents.dataflows.errors import NoMarketDataError, VendorUnavailableError

logger = logging.getLogger(__name__)

API = "https://api.worldbank.org/v2"
COUNTRY = "VNM"
TIMEOUT = 20.0
# A year's figures are taken as published by 1 July of the following year.
PUBLISHED_MONTH, PUBLISHED_DAY = 7, 1
MAX_YEARS = 12

# alias -> WDI indicator id. Names and units come from the API's own metadata.
SERIES = {
    "vn_cpi": "FP.CPI.TOTL.ZG",
    "vn_inflation": "FP.CPI.TOTL.ZG",
    "vn_gdp_growth": "NY.GDP.MKTP.KD.ZG",
    "vn_gdp": "NY.GDP.MKTP.KD.ZG",
    "vn_gdp_per_capita": "NY.GDP.PCAP.CD",
    "vn_gdp_deflator": "NY.GDP.DEFL.KD.ZG",
    "vn_lending_rate": "FR.INR.LEND",
    "vn_deposit_rate": "FR.INR.DPST",
    "vn_real_interest_rate": "FR.INR.RINR",
    "vn_usd_vnd": "PA.NUS.FCRF",
    "vn_exchange_rate": "PA.NUS.FCRF",
    "vn_fx": "PA.NUS.FCRF",
    "vn_unemployment": "SL.UEM.TOTL.ZS",
    "vn_current_account": "BN.CAB.XOKA.GD.ZS",
    "vn_fdi": "BX.KLT.DINV.WD.GD.ZS",
    "vn_broad_money": "FM.LBL.BMNY.ZG",
    "vn_money_supply": "FM.LBL.BMNY.ZG",
    "vn_exports": "NE.EXP.GNFS.ZS",
    "vn_private_credit": "FS.AST.PRVT.GD.ZS",
}
ALIASES = tuple(sorted(SERIES))


def resolve(indicator: str) -> str:
    """The WDI indicator id for an alias or a ``WB:`` id; NoMarketDataError otherwise."""
    key = indicator.strip().lower().replace(" ", "_").replace("-", "_")
    if key in SERIES:
        return SERIES[key]
    if key.startswith("wb:") and len(key) > 3:
        return indicator.strip()[3:].upper()
    raise NoMarketDataError(indicator, indicator, "not a Vietnamese macro alias (vn_*) or a WB: indicator id")


def published_by(year: int) -> date:
    return date(year + 1, PUBLISHED_MONTH, PUBLISHED_DAY)


def _get(path: str, params: dict):
    try:
        response = requests.get(f"{API}/{path}", params={"format": "json", **params}, timeout=TIMEOUT)
    except requests.RequestException as exc:
        raise VendorUnavailableError(f"World Bank API request failed: {type(exc).__name__}") from None
    if response.status_code >= 500 or response.status_code == 429:
        raise VendorUnavailableError(f"World Bank API answered HTTP {response.status_code}")
    try:
        body = response.json()
    except ValueError:
        raise VendorUnavailableError("World Bank API answered something other than JSON") from None
    if not isinstance(body, list):
        raise VendorUnavailableError("World Bank API answered an unexpected shape")
    return body


def fetch(indicator_id: str, country: str = COUNTRY) -> tuple[dict, list[tuple[int, float]]]:
    """The indicator's metadata and its ``(year, value)`` observations, oldest first."""
    body = _get(f"country/{country}/indicator/{indicator_id}", {"per_page": 80, "mrv": 80})
    if len(body) < 2 or not isinstance(body[1], list):
        message = body[0].get("message", [{}])[0].get("value", "") if body and isinstance(body[0], dict) else ""
        raise NoMarketDataError(indicator_id, indicator_id, message or "the World Bank has no such indicator")
    rows = body[1]
    meta = {"name": (rows[0].get("indicator") or {}).get("value", indicator_id) if rows else indicator_id,
            "country": (rows[0].get("country") or {}).get("value", country) if rows else country,
            "updated": body[0].get("lastupdated", "") if isinstance(body[0], dict) else ""}
    points = []
    for row in rows:
        try:
            year, value = int(row["date"]), row["value"]
        except (KeyError, TypeError, ValueError):
            continue
        if value is not None:
            points.append((year, float(value)))
    return meta, sorted(points)


def get_macro_data(indicator: str, as_of_date: str, look_back_days: int | None = None) -> str:
    """A Vietnamese macro series as a markdown report, in the shape of the FRED one.

    ``look_back_days`` below ten years is widened to ten: an annual series needs
    years to show a trend. Years not yet published by ``as_of_date`` are withheld.
    """
    indicator_id = resolve(indicator)
    as_of = datetime.strptime(as_of_date, "%Y-%m-%d").date()
    meta, points = fetch(indicator_id)
    years_back = max(10, (look_back_days or 0) // 365)
    known = [(y, v) for y, v in points if published_by(y) <= as_of]
    shown = [(y, v) for y, v in known if y >= as_of.year - years_back][-MAX_YEARS:]
    header = (f"## World Bank WDI: {meta['name']} ({indicator_id}), {meta['country']}\n"
              f"- Frequency: Annual\n"
              f"- Years shown: those published by {as_of_date} (a year's figure counts as published on "
              f"{PUBLISHED_DAY} July of the next year); WDI last updated {meta['updated'] or 'n/a'}\n")
    if not shown:
        latest = f"; the latest the WDI holds is {points[-1][0]}" if points else ""
        return header + f"\nNo value published by {as_of_date}{latest}."
    (first_year, first), (last_year, last) = shown[0], shown[-1]
    delta = last - first
    summary = (f"\n**Latest:** {last:,.2f} ({last_year}) | **Change from {first_year} to {last_year}:** "
               f"{delta:+,.2f}, from {first:,.2f}\n")
    withheld = [y for y, _ in points if y > last_year]
    note = f"\n_({', '.join(str(y) for y in withheld)} withheld: not published by {as_of_date})_\n" if withheld else ""
    table = "\n| Year | Value |\n| --- | --- |\n" + "\n".join(f"| {y} | {v:,.2f} |" for y, v in shown) + "\n"
    return header + summary + note + table
