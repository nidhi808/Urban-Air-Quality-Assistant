"""Official India CPCB National Air Quality Index (NAQI) calculator.

Implements CPCB piecewise linear breakpoints and minimum-pollutant validity rules.
Never invents an overall NAQI when minimum pollutant requirements are not met.
"""

from __future__ import annotations

from typing import Dict, Optional, Tuple

# Official CPCB NAQI Breakpoints: (conc_low, conc_high, aqi_low, aqi_high)
# Units: PM2.5, PM10, NO2, SO2, O3, NH3 in ug/m3; CO in mg/m3.
CPCB_BREAKPOINTS: Dict[str, Tuple[Tuple[float, float, int, int], ...]] = {
    "pm25": (
        (0.0, 30.0, 0, 50),
        (30.0, 60.0, 51, 100),
        (60.0, 90.0, 101, 200),
        (90.0, 120.0, 201, 300),
        (120.0, 250.0, 301, 400),
        (250.0, 380.0, 401, 500),
    ),
    "pm10": (
        (0.0, 50.0, 0, 50),
        (50.0, 100.0, 51, 100),
        (100.0, 250.0, 101, 200),
        (250.0, 350.0, 201, 300),
        (350.0, 430.0, 301, 400),
        (430.0, 510.0, 401, 500),
    ),
    "no2": (
        (0.0, 40.0, 0, 50),
        (40.0, 80.0, 51, 100),
        (80.0, 180.0, 101, 200),
        (180.0, 280.0, 201, 300),
        (280.0, 400.0, 301, 400),
        (400.0, 520.0, 401, 500),
    ),
    "o3": (
        (0.0, 50.0, 0, 50),
        (50.0, 100.0, 51, 100),
        (100.0, 168.0, 101, 200),
        (168.0, 208.0, 201, 300),
        (208.0, 748.0, 301, 400),
        (748.0, 1000.0, 401, 500),
    ),
    "co": (
        (0.0, 1.0, 0, 50),
        (1.0, 2.0, 51, 100),
        (2.0, 10.0, 101, 200),
        (10.0, 17.0, 201, 300),
        (17.0, 34.0, 301, 400),
        (34.0, 50.0, 401, 500),
    ),
    "so2": (
        (0.0, 40.0, 0, 50),
        (40.0, 80.0, 51, 100),
        (80.0, 380.0, 101, 200),
        (380.0, 800.0, 201, 300),
        (800.0, 1600.0, 301, 400),
        (1600.0, 2100.0, 401, 500),
    ),
    "nh3": (
        (0.0, 200.0, 0, 50),
        (200.0, 400.0, 51, 100),
        (400.0, 800.0, 101, 200),
        (800.0, 1200.0, 201, 300),
        (1200.0, 1800.0, 301, 400),
        (1800.0, 2400.0, 401, 500),
    ),
}


def naqi_category(aqi: Optional[int]) -> str:
    if aqi is None:
        return "Unavailable"
    if aqi <= 50:
        return "Good"
    if aqi <= 100:
        return "Satisfactory"
    if aqi <= 200:
        return "Moderate"
    if aqi <= 300:
        return "Poor"
    if aqi <= 400:
        return "Very Poor"
    return "Severe"


def compute_sub_index(pollutant: str, concentration: Optional[float]) -> Optional[int]:
    """Compute official CPCB sub-index for a single pollutant concentration."""
    if concentration is None or concentration < 0:
        return None
    ranges = CPCB_BREAKPOINTS.get(pollutant)
    if not ranges:
        return None

    for c_low, c_high, i_low, i_high in ranges:
        if concentration <= c_high:
            if c_high == c_low:
                return i_low
            sub = ((i_high - i_low) / (c_high - c_low)) * (concentration - c_low) + i_low
            return int(round(sub))

    # Above highest CPCB breakpoint ceiling -> cap at 500 per official scale
    return 500


REQUIRED_CPCB_AVERAGING: Dict[str, str] = {
    "pm25": "24h_avg",
    "pm10": "24h_avg",
    "no2": "24h_avg",
    "so2": "24h_avg",
    "nh3": "24h_avg",
    "co": "8h_avg",
    "o3": "8h_avg",
}


def compute_cpcb_naqi_detailed(
    pollutants: Dict[str, Optional[float]],
    enforce_min_pollutants: bool = True,
    averaging_windows: Optional[Dict[str, str]] = None,
) -> Dict[str, object]:
    """Calculate CPCB NAQI with strict averaging-window compliance and exclusion diagnostics."""
    sub_indices: Dict[str, int] = {}
    excluded: Dict[str, str] = {}

    for name, value in pollutants.items():
        if name not in CPCB_BREAKPOINTS:
            continue
        if averaging_windows is not None and averaging_windows:
            req_win = REQUIRED_CPCB_AVERAGING.get(name)
            actual_win = averaging_windows.get(name)
            if actual_win != req_win:
                if value is not None:
                    excluded[name] = f"requires {req_win}, got {actual_win or 'unspecified'}"
                continue
        sub = compute_sub_index(name, value)
        if sub is not None:
            sub_indices[name] = sub

    has_particulate = ("pm25" in sub_indices) or ("pm10" in sub_indices)

    if enforce_min_pollutants and (len(sub_indices) < 3 or not has_particulate):
        excl_txt = (
            " Excluded non-compliant readings: "
            + ", ".join(f"{k.upper()} ({reason})" for k, reason in excluded.items())
            + "."
            if excluded
            else ""
        )
        note = (
            f"CPCB NAQI requires at least 3 pollutants with compliant 24h/8h averaging windows "
            f"(available compliant: {len(sub_indices)}).{excl_txt}"
        )
        return {
            "naqi": None,
            "category": "Unavailable",
            "prominent_pollutant": None,
            "sub_indices": sub_indices,
            "excluded_pollutants": excluded,
            "note": note,
            "basis": "unavailable",
        }

    if not sub_indices:
        return {
            "naqi": None,
            "category": "Unavailable",
            "prominent_pollutant": None,
            "sub_indices": sub_indices,
            "excluded_pollutants": excluded,
            "note": "No valid pollutant measurements available.",
            "basis": "unavailable",
        }

    prominent = max(sub_indices, key=lambda k: sub_indices[k])
    overall = sub_indices[prominent]
    if enforce_min_pollutants:
        basis = "official_cpcb"
        excl_txt = (
            " Excluded non-compliant readings: "
            + ", ".join(f"{k.upper()} ({reason})" for k, reason in excluded.items())
            + "."
            if excluded
            else ""
        )
        note = f"Computed using official CPCB NAQI breakpoints on compliant 24h (PM/NO2/SO2/NH3) and 8h (CO/O3) averages.{excl_txt}"
    else:
        basis = "partial_estimate"
        note = "Estimated sub-index AQI (insufficient multi-pollutant coverage for full CPCB compliance)."

    return {
        "naqi": overall,
        "category": naqi_category(overall),
        "prominent_pollutant": prominent.upper(),
        "sub_indices": sub_indices,
        "excluded_pollutants": excluded,
        "note": note,
        "basis": basis,
    }


def compute_cpcb_naqi(
    pollutants: Dict[str, Optional[float]],
    enforce_min_pollutants: bool = True,
    averaging_windows: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[int], str, Optional[str], Dict[str, int], str]:
    """Calculate overall CPCB NAQI, category, prominent pollutant, and validity note.

    CPCB rules require >= 3 valid pollutants with at least one particulate (PM2.5 or PM10).
    """
    res = compute_cpcb_naqi_detailed(
        pollutants,
        enforce_min_pollutants=enforce_min_pollutants,
        averaging_windows=averaging_windows,
    )
    return (
        res["naqi"],
        res["category"],
        res["prominent_pollutant"],
        res["sub_indices"],
        res["note"],
    )
