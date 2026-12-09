"""
AirWatch NCR: the agent's native Python functions and their JSON schemas.

The LLM never runs these functions itself. It only asks for one by name with JSON
arguments; execute_tool() runs the real Python function and sends the result back.
"""
from __future__ import annotations

import json
import math

# CPCB National AQI bands: (BLo, BHi, ILo, IHi), 24-hour averages in ug/m3
BANDS = {
    "PM2.5": [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300),
              (120, 250, 300, 400), (250, 380, 400, 500)],
    "PM10": [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300),
             (350, 430, 300, 400), (430, 510, 400, 500)],
}
CATEGORIES = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"),
              (400, "Very Poor"), (500, "Severe")]
ACTIVITIES = ["walk", "run", "cycling", "outdoor sports", "school assembly", "commute"]
STRENUOUS = {"run", "cycling", "outdoor sports"}


# ---------------------------------------------------------------- validation
def _number(value, name, low=0.0, high=2000.0):
    """Accept int/float (or numeric text); reject text, booleans, NaN and out-of-range values."""
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a number, not true/false.")
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a number; got {value!r}.")
    if math.isnan(x) or math.isinf(x):
        raise ValueError(f"{name} must be a real number.")
    if not low <= x <= high:
        raise ValueError(f"{name} = {x:g} is outside the possible range {low:g} to {high:g}.")
    return x


def _sub_index(pollutant, c):
    for blo, bhi, ilo, ihi in BANDS[pollutant]:
        if c <= bhi:
            return math.floor((ihi - ilo) / (bhi - blo) * (c - blo) + ilo + 0.5), (blo, bhi, ilo, ihi)
    return 500, None


def _category(aqi):
    return next(name for top, name in CATEGORIES if aqi <= top)


# ---------------------------------------------------------------- native functions
def calculate_aqi(pm25=None, pm10=None):
    """National AQI from 24-hour average PM2.5 and/or PM10 (ug/m3)."""
    if pm25 is None and pm10 is None:
        raise ValueError("Give at least one of pm25 or pm10.")
    result = {"sub_indices": {}, "working": {}}
    for name, value in (("PM2.5", pm25), ("PM10", pm10)):
        if value is None:
            continue
        c = _number(value, name)
        si, band = _sub_index(name, c)
        result["sub_indices"][name] = si
        result["working"][name] = ("above the last band, capped at 500" if band is None else
                                   f"band {band[0]}-{band[1]} -> index {band[2]}-{band[3]}: "
                                   f"({band[3]}-{band[2]})/({band[1]}-{band[0]}) x ({c:g}-{band[0]}) + {band[2]} = {si}")
    dominant = max(result["sub_indices"], key=result["sub_indices"].get)
    aqi = result["sub_indices"][dominant]
    result.update(aqi=aqi, category=_category(aqi), dominant_pollutant=dominant)
    if len(result["sub_indices"]) == 1:
        result["note"] = "Only one pollutant given, so this AQI is indicative."
    return result


def average_readings(values, pollutant="PM2.5"):
    """Average of hourly readings, with the hour of the highest reading and a coverage check."""
    if pollutant not in BANDS:
        raise ValueError(f"pollutant must be PM2.5 or PM10; got {pollutant!r}.")
    if not isinstance(values, list) or not values:
        raise ValueError("values must be a non-empty list of hourly readings.")
    if len(values) > 168:
        raise ValueError("At most 168 hourly readings (one week) can be averaged.")
    nums = [_number(v, f"reading {i + 1}") for i, v in enumerate(values)]
    peak = max(range(len(nums)), key=nums.__getitem__)
    hours = len(nums)
    return {
        "pollutant": pollutant, "hours": hours, "mean": round(sum(nums) / hours, 1),
        "min": min(nums), "max": max(nums), "max_reading_number": peak + 1,
        "coverage": ("enough for a daily average (CPCB needs at least 16 hours)" if hours >= 16 else
                     f"only {hours} hours: an AQI from this average is indicative, not official"),
    }


def compare_locations(locations):
    """Rank locations by AQI and report the gap between the worst and the best."""
    if not isinstance(locations, list) or len(locations) < 2:
        raise ValueError("Give at least two locations, each with a name and an aqi.")
    rows = []
    for i, loc in enumerate(locations, 1):
        if not isinstance(loc, dict) or "name" not in loc or "aqi" not in loc:
            raise ValueError(f"Location {i} needs both 'name' and 'aqi'.")
        aqi = round(_number(loc["aqi"], f"AQI of {loc['name']}", 0, 500))
        rows.append({"name": str(loc["name"]), "aqi": aqi, "category": _category(aqi)})
    rows.sort(key=lambda r: r["aqi"], reverse=True)
    for rank, r in enumerate(rows, 1):
        r["rank"] = rank
    worst, best = rows[0], rows[-1]
    return {"ranking": rows, "worst": worst["name"], "best": best["name"],
            "difference": worst["aqi"] - best["aqi"],
            "same_category": worst["category"] == best["category"]}


def activity_advice(aqi, activity, sensitive=False):
    """Can this activity go ahead at this AQI? Sensitive = asthma, heart or lung disease, children, elderly."""
    aqi = round(_number(aqi, "aqi", 0, 500))
    if activity not in ACTIVITIES:
        raise ValueError(f"activity must be one of {', '.join(ACTIVITIES)}; got {activity!r}.")
    strenuous = activity in STRENUOUS
    cat = _category(aqi)
    if aqi <= 100:
        decision = "go ahead"
        detail = "Air quality is acceptable." + (" Watch for symptoms." if sensitive and aqi > 50 else "")
    elif aqi <= 200:
        if sensitive and strenuous:
            decision, detail = "avoid", "Sensitive people should not do strenuous activity outdoors at this level."
        elif strenuous:
            decision, detail = "limit", "Keep it under an hour and at lower intensity."
        else:
            decision, detail = "go ahead", "Fine for most people; sensitive people should keep it short."
    elif aqi <= 300:
        if strenuous or sensitive:
            decision, detail = "move indoors", "Do this indoors or postpone it."
        else:
            decision, detail = "limit", "Keep it short; avoid busy roads and early morning hours."
    elif aqi <= 400:
        if activity == "commute" and not sensitive:
            decision, detail = "limit", "Commute only if needed; wear an N95 mask and keep car windows closed."
        else:
            decision, detail = "avoid", "Avoid outdoor exertion; hold school assemblies and sports indoors."
    else:
        decision, detail = "avoid", "Everyone should avoid outdoor activity; use an N95 mask for essential trips."
    return {"aqi": aqi, "category": cat, "activity": activity, "sensitive_group": bool(sensitive),
            "decision": decision, "advice": detail}


FUNCTIONS = {f.__name__: f for f in (calculate_aqi, average_readings, compare_locations, activity_advice)}

# ---------------------------------------------------------------- JSON schemas
TOOLS = [
    {"type": "function", "function": {
        "name": "calculate_aqi",
        "description": "Calculate the Indian National AQI (CPCB) from 24-hour average PM2.5 and/or PM10 "
                       "concentrations in ug/m3. Returns sub-indices, AQI, category and dominant pollutant.",
        "parameters": {"type": "object", "properties": {
            "pm25": {"type": "number", "description": "24-hour average PM2.5 in ug/m3"},
            "pm10": {"type": "number", "description": "24-hour average PM10 in ug/m3"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "average_readings",
        "description": "Average a list of HOURLY readings of one pollutant. Use this before calculate_aqi "
                       "when the user gives hourly values instead of a 24-hour average.",
        "parameters": {"type": "object", "properties": {
            "values": {"type": "array", "items": {"type": "number"}, "description": "hourly readings in ug/m3"},
            "pollutant": {"type": "string", "enum": ["PM2.5", "PM10"]}},
            "required": ["values", "pollutant"]}}},
    {"type": "function", "function": {
        "name": "compare_locations",
        "description": "Rank two or more locations by AQI and give the difference between worst and best.",
        "parameters": {"type": "object", "properties": {
            "locations": {"type": "array", "items": {"type": "object", "properties": {
                "name": {"type": "string"}, "aqi": {"type": "number"}}, "required": ["name", "aqi"]}}},
            "required": ["locations"]}}},
    {"type": "function", "function": {
        "name": "activity_advice",
        "description": "Decide whether an outdoor activity should go ahead at a given AQI.",
        "parameters": {"type": "object", "properties": {
            "aqi": {"type": "integer", "description": "AQI value, 0 to 500"},
            "activity": {"type": "string", "enum": ACTIVITIES},
            "sensitive": {"type": "boolean", "description": "true for children, elderly, asthma, heart or lung disease"}},
            "required": ["aqi", "activity"]}}},
]


def execute_tool(name, arguments_json):
    """Run the function the model asked for. Never raises: problems go back to the model as {'error': ...}."""
    if name not in FUNCTIONS:
        return {"error": f"There is no function called '{name}'. Available: {', '.join(FUNCTIONS)}."}
    try:
        args = json.loads(arguments_json) if arguments_json else {}
        if not isinstance(args, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        return {"error": "The arguments were not a valid JSON object."}
    try:
        return FUNCTIONS[name](**args)
    except ValueError as err:
        return {"error": str(err)}
    except TypeError as err:
        return {"error": f"Wrong arguments for {name}: {err}"}
