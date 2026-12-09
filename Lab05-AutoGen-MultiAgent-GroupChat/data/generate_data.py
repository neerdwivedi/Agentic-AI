"""
Generate the AirWatch NCR dataset: hourly air quality readings from five
monitoring stations in Delhi NCR, 1 to 14 November 2026.

The data is simulated with a fixed random seed, so every run gives the same
file. Each station is given a known behaviour, so every analysis has a
"true answer" to find:

  AV  Anand Vihar, Delhi     very high pollution all fortnight (Severe days)
  ITO ITO, Delhi             high, with strong evening traffic peaks
  DW  Dwarka Sector 8, Delhi high at first, steadily improving over the fortnight
  GGN Sector 51, Gurugram    moderate, but with sensor faults (a stuck sensor
                             for 10 hours, one negative reading, one spike)
  NOI Sector 62, Noida       steadily worsening over the fortnight

Columns: timestamp, station_id, station_name, city, pm25_ugm3, pm10_ugm3, no2_ugm3
Units: micrograms per cubic metre (ug/m3).
"""
from pathlib import Path
import numpy as np
import pandas as pd

SEED = 2217
HOURS = pd.date_range("2026-11-01 00:00", "2026-11-14 23:00", freq="h")

STATIONS = [
    # id, name, city, base PM2.5, PM10/PM2.5 ratio, base NO2
    ("AV", "Anand Vihar", "Delhi", 290, 1.75, 85),
    ("ITO", "ITO", "Delhi", 190, 1.70, 95),
    ("DW", "Dwarka Sector 8", "Delhi", 150, 1.65, 45),
    ("GGN", "Sector 51", "Gurugram", 110, 1.80, 40),
    ("NOI", "Sector 62", "Noida", 95, 1.70, 50),
]


def diurnal(hour):
    """Pollution is highest at night and early morning (temperature inversion)
    and lowest in the afternoon, when the mixing layer is deepest."""
    return 1 + 0.28 * np.cos(2 * np.pi * (hour - 3) / 24)


def make_station(rng, sid, name, city, base, ratio, base_no2):
    n = len(HOURS)
    hour = HOURS.hour.to_numpy()
    level = np.full(n, float(base))

    if sid == "ITO":                       # evening rush hour, 18:00 to 22:00
        level *= np.where((hour >= 18) & (hour <= 22), 1.35, 1.0)
    if sid == "DW":                        # improving: about -45% over 14 days
        level *= 1 - 0.45 * np.arange(n) / (n - 1)
    if sid == "NOI":                       # worsening: about +60% over 14 days
        level *= 1 + 0.6 * np.arange(n) / (n - 1)

    # slowly varying weather effect shared by the day, plus hourly noise
    weather = np.repeat(rng.normal(1.0, 0.08, 14), 24)
    pm25 = level * diurnal(hour) * weather * rng.lognormal(0, 0.12, n)
    pm10 = pm25 * ratio * rng.lognormal(0, 0.08, n)
    no2 = base_no2 * (1 + 0.25 * np.where((hour >= 8) & (hour <= 11) | (hour >= 18) & (hour <= 21), 1, 0)) \
        * rng.lognormal(0, 0.15, n)

    df = pd.DataFrame({
        "timestamp": HOURS.strftime("%Y-%m-%d %H:%M"),
        "station_id": sid, "station_name": name, "city": city,
        "pm25_ugm3": pm25.round(1), "pm10_ugm3": pm10.round(1), "no2_ugm3": no2.round(1),
    })

    if sid == "GGN":                       # sensor faults
        stuck = df.index[(df.timestamp >= "2026-11-06 02:00") & (df.timestamp <= "2026-11-06 11:00")]
        df.loc[stuck, "pm25_ugm3"] = 88.0                       # sensor stuck at one value
        df.loc[df.timestamp == "2026-11-10 15:00", "pm25_ugm3"] = -12.0   # impossible negative
        df.loc[df.timestamp == "2026-11-12 04:00", "pm25_ugm3"] = 985.0   # electrical spike
    return df


def generate():
    rng = np.random.default_rng(SEED)
    return pd.concat([make_station(rng, *s) for s in STATIONS], ignore_index=True)


if __name__ == "__main__":
    out = Path(__file__).with_name("ncr_air_quality.csv")
    data = generate()
    data.to_csv(out, index=False)
    print(f"Saved {len(data)} rows to {out.name}")
    print(data.groupby("station_id")[["pm25_ugm3", "pm10_ugm3", "no2_ugm3"]].mean().round(1))
