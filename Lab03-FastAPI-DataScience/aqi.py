"""
Air quality calculations used by the API (pure Python, no web code here).

1. CPCB National AQI for PM2.5 and PM10
2. Sensor data quality check (missing, negative, out of range, stuck sensor, spikes)
3. Trend test on daily values (least-squares slope and Mann-Kendall test)
"""
from __future__ import annotations

import math
from statistics import mean, median

# ---------------------------------------------------------------- 1. AQI
# (BLo, BHi, ILo, IHi): concentration band in ug/m3 -> index band, 24-hour averages
BREAKPOINTS = {
    "PM2.5": [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300),
              (120, 250, 300, 400), (250, 380, 400, 500)],
    "PM10": [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300),
             (350, 430, 300, 400), (430, 510, 400, 500)],
}
CATEGORIES = [  # (upper AQI, name, health advice)
    (50, "Good", "Minimal impact. Normal outdoor activity."),
    (100, "Satisfactory", "Minor breathing discomfort for sensitive people."),
    (200, "Moderate", "Breathing discomfort for people with asthma, lung or heart disease, "
                      "children and older adults. Sensitive groups should reduce long outdoor exertion."),
    (300, "Poor", "Breathing discomfort for most people on prolonged exposure. "
                  "Everyone should reduce outdoor exertion."),
    (400, "Very Poor", "Respiratory illness on prolonged exposure. Avoid outdoor exercise; "
                       "sensitive groups should stay indoors."),
    (500, "Severe", "Affects healthy people and seriously affects those with existing disease. "
                    "Avoid all outdoor activity."),
]


class AnalysisError(ValueError):
    """Input that passes validation but cannot be analysed (returned as HTTP 400)."""


def sub_index(pollutant: str, concentration: float) -> int:
    """Linear interpolation inside the CPCB band; capped at 500 above the last band."""
    if concentration < 0:
        raise AnalysisError("Concentrations cannot be negative.")
    for blo, bhi, ilo, ihi in BREAKPOINTS[pollutant]:
        if concentration <= bhi:
            return math.floor((ihi - ilo) / (bhi - blo) * (concentration - blo) + ilo + 0.5)
    return 500


def category(aqi: int) -> tuple[str, str]:
    for top, name, advice in CATEGORIES:
        if aqi <= top:
            return name, advice
    return CATEGORIES[-1][1], CATEGORIES[-1][2]


def calculate_aqi(pm25: float | None = None, pm10: float | None = None) -> dict:
    subs = {}
    if pm25 is not None:
        subs["PM2.5"] = sub_index("PM2.5", pm25)
    if pm10 is not None:
        subs["PM10"] = sub_index("PM10", pm10)
    if not subs:
        raise AnalysisError("Give at least one of pm25 or pm10.")
    dominant = max(subs, key=subs.get)
    value = subs[dominant]
    name, advice = category(value)
    return {"aqi": value, "category": name, "dominant_pollutant": dominant,
            "sub_indices": subs, "health_advice": advice,
            "note": None if len(subs) == 2 else
            "Only one pollutant given: CPCB requires at least three pollutants (one of them PM) "
            "for an official AQI, so treat this as indicative."}


# ---------------------------------------------------------------- 2. sensor check
def sensor_check(values: list, valid_max: float = 999.0, stuck_hours: int = 6,
                 window: int = 7, spike_threshold: float = 6.0) -> dict:
    """Flag readings that cannot be trusted.

    - missing: None
    - negative: below 0 (physically impossible)
    - out_of_range: above valid_max (beyond the sensor's range)
    - stuck: the same value repeated stuck_hours or more times in a row
    - spike: Hampel filter. A point is a spike if it is more than spike_threshold
      robust standard deviations from the median of its neighbours
      (robust sd = 1.4826 x median absolute deviation) AND more than double
      (or less than half) that median. The second condition stops normal
      hour-to-hour swings in pollution from being flagged.
    """
    n = len(values)
    if n < window:
        raise AnalysisError(f"At least {window} readings are needed for the spike check; got {n}.")
    flags: dict[int, str] = {}
    for i, v in enumerate(values):
        if v is None:
            flags[i] = "missing"
        elif v < 0:
            flags[i] = "negative"
        elif v > valid_max:
            flags[i] = "out_of_range"

    # stuck sensor: runs of identical numeric values
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[j + 1] is not None and values[j + 1] == values[i]:
            j += 1
        if values[i] is not None and j - i + 1 >= stuck_hours:
            for k in range(i, j + 1):
                flags.setdefault(k, "stuck")
        i = j + 1

    # spikes (Hampel filter) on readings that are not already flagged
    half = window // 2
    for i in range(n):
        if i in flags:
            continue
        neigh = [values[k] for k in range(max(0, i - half), min(n, i + half + 1))
                 if k != i and k not in flags]
        if len(neigh) < 3:
            continue
        med = median(neigh)
        mad = median(abs(x - med) for x in neigh)
        robust_sd = max(1.4826 * mad, 0.05 * med, 1.0)   # floor avoids dividing by ~0
        far = abs(values[i] - med) > spike_threshold * robust_sd
        jump = values[i] > 2 * med or values[i] < 0.5 * med
        if far and jump:
            flags[i] = "spike"

    clean = [v for i, v in enumerate(values) if i not in flags]
    counts = {}
    for reason in flags.values():
        counts[reason] = counts.get(reason, 0) + 1
    return {
        "n_readings": n,
        "n_flagged": len(flags),
        "n_valid": len(clean),
        "percent_valid": round(100 * len(clean) / n, 1),
        "counts": counts,
        "flagged": [{"index": i, "value": values[i], "reason": r} for i, r in sorted(flags.items())],
        "mean_raw": round(mean(v for v in values if v is not None), 2) if any(v is not None for v in values) else None,
        "mean_clean": round(mean(clean), 2) if clean else None,
        "usable": len(clean) / n >= 0.75,
        "verdict": ("Data is usable." if len(clean) / n >= 0.75 else
                    "Less than 75% of readings are valid; CPCB needs at least 16 of 24 hours "
                    "for a daily average, so do not report an AQI from this data."),
    }


# ---------------------------------------------------------------- 3. trend
def trend_test(values: list, alpha: float = 0.05) -> dict:
    """Is there a monotonic trend in a series of daily values?

    - Least-squares slope (units per day) and percent change over the period.
    - Mann-Kendall test: S = sum of sign(x_j - x_i) over all pairs i < j.
      Var(S) = n(n-1)(2n+5)/18 (no tie correction), Z with continuity
      correction, two-sided p-value from the normal distribution.
    """
    n = len(values)
    if n < 4:
        raise AnalysisError(f"At least 4 values are needed for a trend test; got {n}.")
    if len(set(values)) == 1:
        raise AnalysisError("All values are identical, so there is no trend to test.")
    xs = list(range(n))
    xbar, ybar = mean(xs), mean(values)
    slope = sum((x - xbar) * (y - ybar) for x, y in zip(xs, values)) / sum((x - xbar) ** 2 for x in xs)

    s = sum((values[j] > values[i]) - (values[j] < values[i]) for i in range(n) for j in range(i + 1, n))
    var_s = n * (n - 1) * (2 * n + 5) / 18
    z = 0.0 if s == 0 else (s - 1 if s > 0 else s + 1) / math.sqrt(var_s)
    p = math.erfc(abs(z) / math.sqrt(2))
    if p < alpha:
        direction = "increasing" if s > 0 else "decreasing"
    else:
        direction = "no significant trend"
    first, last = values[0], values[-1]
    return {
        "n": n, "slope_per_day": round(slope, 3),
        "fitted_change_percent": round(100 * slope * (n - 1) / (ybar - slope * (n - 1) / 2), 1),
        "mann_kendall_s": s, "z": round(z, 3), "p_value": round(p, 4),
        "trend": direction, "significant": p < alpha,
        "first_value": first, "last_value": last,
    }
