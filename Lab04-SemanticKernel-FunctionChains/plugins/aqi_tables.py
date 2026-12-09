"""CPCB National AQI breakpoints and categories for PM2.5 and PM10 (24-hour averages, ug/m3)."""
import math

BREAKPOINTS = {
    "pm25": [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300),
             (120, 250, 300, 400), (250, 380, 400, 500)],
    "pm10": [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300),
             (350, 430, 300, 400), (430, 510, 400, 500)],
}
CATEGORIES = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"),
              (400, "Very Poor"), (500, "Severe")]
ADVICE = {
    "Good": "Normal outdoor activity.",
    "Satisfactory": "Sensitive people should watch for breathing discomfort.",
    "Moderate": "People with asthma, heart or lung disease, children and older adults should cut down long outdoor exertion.",
    "Poor": "Everyone should reduce prolonged outdoor exertion; sensitive groups should avoid it.",
    "Very Poor": "Avoid outdoor exercise; sensitive groups should stay indoors; keep windows closed at night and early morning.",
    "Severe": "Everyone should avoid outdoor activity; schools should move activities indoors; use N95 masks outside.",
}


def sub_index(pollutant, c):
    for blo, bhi, ilo, ihi in BREAKPOINTS[pollutant]:
        if c <= bhi:
            return math.floor((ihi - ilo) / (bhi - blo) * (c - blo) + ilo + 0.5)
    return 500


def category(aqi):
    return next(name for top, name in CATEGORIES if aqi <= top)
