"""Measurement validation, unit normalization, IST timestamps, and freshness checks."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from app.schemas import FreshnessStatus, PollutantSet

IST = timezone(timedelta(hours=5, minutes=30))

# Physical plausibility bounds (ug/m3, CO in mg/m3)
PHYSICAL_LIMITS: Dict[str, Tuple[float, float]] = {
    "pm25": (0.0, 1500.0),
    "pm10": (0.0, 2500.0),
    "no2": (0.0, 2000.0),
    "so2": (0.0, 2000.0),
    "co": (0.0, 100.0),
    "o3": (0.0, 1000.0),
    "nh3": (0.0, 2400.0),
}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def parse_timestamp_ist(raw_ts: Optional[str]) -> Optional[datetime]:
    if not raw_ts:
        return None
    text = raw_ts.strip()
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except ValueError:
        pass

    for fmt in ("%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def classify_freshness(
    measured_at: Optional[datetime],
    now: Optional[datetime] = None,
) -> Tuple[FreshnessStatus, Optional[int]]:
    """Return freshness badge and age in minutes. Never marks stale readings as live."""
    if measured_at is None:
        return FreshnessStatus.UNAVAILABLE, None
    ref = now or datetime.now(IST)
    age_min = max(0, int((ref - measured_at).total_seconds() // 60))
    if age_min <= 90:
        return FreshnessStatus.LIVE, age_min
    if age_min <= 360:
        return FreshnessStatus.DELAYED, age_min
    return FreshnessStatus.UNAVAILABLE, age_min


def validate_pollutants(raw: Dict[str, Optional[float]]) -> Tuple[PollutantSet, List[str]]:
    """Validate physical plausibility without zero-imputation for missing values."""
    flags: List[str] = []
    cleaned: Dict[str, Optional[float]] = {}

    for key, (low, high) in PHYSICAL_LIMITS.items():
        val = raw.get(key)
        if val is None:
            cleaned[key] = None
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            flags.append(f"Invalid non-numeric reading dropped for {key.upper()}")
            cleaned[key] = None
            continue
        if math.isnan(num) or math.isinf(num):
            flags.append(f"Missing/NaN reading preserved as unavailable for {key.upper()}")
            cleaned[key] = None
            continue
        if num < low or num > high:
            flags.append(f"Out-of-range {key.upper()}={num} dropped (valid {low}..{high})")
            cleaned[key] = None
            continue
        # CO is expressed in mg/m3 (CPCB limits 1.0–2.0 mg/m3); preserve 4 decimals so small valid values don't round to 0.0
        cleaned[key] = round(num, 4) if key == "co" else round(num, 2)

    return PollutantSet(**cleaned), flags
