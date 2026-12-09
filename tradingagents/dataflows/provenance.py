"""Source and observation metadata for dashboard market data."""

from datetime import UTC, date, datetime
from typing import Literal, TypedDict

from tradingagents.dataflows.date_window import MAX_MARKET_DATA_AGE_DAYS, get_current_date

ObservationStatus = Literal["available", "stale", "missing", "undisclosed", "unverified"]


class Observation(TypedDict):
    source: str
    observed_on: str | None
    status: ObservationStatus


def observation_date(value: object) -> date | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, UTC).date()
        except (OSError, OverflowError, ValueError):
            return None
    if isinstance(value, str):
        value = value.strip()
        try:
            return datetime.fromisoformat(value).date()
        except ValueError:
            pass
        for pattern in ("%d-%m-%Y", "%d-%b-%Y"):
            try:
                return datetime.strptime(value.split(" ", 1)[0], pattern).date()
            except ValueError:
                continue
    return None


def observation(
    source: str,
    value: object,
    observed_on: object = None,
    *,
    absent: Literal["missing", "undisclosed", "unverified"] = "missing",
    check_age: bool = False,
) -> Observation:
    day = observation_date(observed_on)
    status: ObservationStatus = "available"
    if value is None:
        status = absent
    elif check_age and day is not None:
        age = (date.fromisoformat(get_current_date()) - day).days
        if age < 0:
            status = "unverified"
        elif age > MAX_MARKET_DATA_AGE_DAYS:
            status = "stale"
    return {"source": source, "observed_on": day.isoformat() if day else None, "status": status}


def observation_text(entry: Observation) -> str:
    return (
        f"{entry['source']} · {entry['observed_on'] or 'observation date unavailable'}"
        f" · {entry['status']}"
    )
