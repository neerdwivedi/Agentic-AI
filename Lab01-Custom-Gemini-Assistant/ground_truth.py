"""
Reference answers for the AirWatch NCR test prompts.

Every number the Gemini assistant gives is checked against this script.
Formula (CPCB National AQI): for a concentration C in the band [BLo, BHi]
with index band [ILo, IHi]:

    sub-index = (IHi - ILo) / (BHi - BLo) * (C - BLo) + ILo

The AQI is the highest of the pollutant sub-indices. Run: python ground_truth.py
"""
import math

# (BLo, BHi, ILo, IHi) for 24-hour averages in ug/m3
BREAKPOINTS = {
    "PM2.5": [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300),
              (120, 250, 300, 400), (250, 380, 400, 500)],
    "PM10": [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300),
             (350, 430, 300, 400), (430, 510, 400, 500)],
}
CATEGORIES = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"),
              (400, "Very Poor"), (500, "Severe")]


def sub_index(pollutant, c):
    for blo, bhi, ilo, ihi in BREAKPOINTS[pollutant]:
        if c <= bhi:
            exact = (ihi - ilo) / (bhi - blo) * (c - blo) + ilo
            return math.floor(exact + 0.5), exact          # round half up
    return 500, 500.0


def category(aqi):
    return next(name for top, name in CATEGORIES if aqi <= top)


def p1():
    print("P1  Daily AQI for three stations (24-hour averages)")
    stations = {"Anand Vihar": (268, 455), "Dwarka Sector 8": (84, 190), "Noida Sector 62": (58, 112)}
    for name, (pm25, pm10) in stations.items():
        s25, e25 = sub_index("PM2.5", pm25)
        s10, e10 = sub_index("PM10", pm10)
        aqi = max(s25, s10)
        dom = "PM2.5" if s25 >= s10 else "PM10"
        print(f"  {name:<16} PM2.5 sub-index {e25:7.2f} -> {s25:3d} | PM10 sub-index {e10:7.2f} -> {s10:3d}"
              f" | AQI {aqi} {category(aqi)}, dominant {dom}")


def p3():
    print("\nP3  Twelve hourly PM2.5 readings at ITO (18:00 to 05:00)")
    hours = ["18:00", "19:00", "20:00", "21:00", "22:00", "23:00", "00:00", "01:00", "02:00", "03:00", "04:00", "05:00"]
    pm25 = [142, 168, 195, 210, 204, 188, 176, 171, 165, 160, 158, 151]
    mean = sum(pm25) / len(pm25)
    s, e = sub_index("PM2.5", mean)
    worst = max(range(len(pm25)), key=pm25.__getitem__)
    print(f"  12-hour mean {mean:.1f} ug/m3, PM2.5 sub-index {e:.2f} -> {s} ({category(s)})")
    print(f"  Highest hour {hours[worst]} at {pm25[worst]} ug/m3")
    print("  Only 12 of 24 hours: the value is indicative, not an official daily AQI")


def p4():
    print("\nP4  Data quality problems in the Gurugram readings")
    raw = ["96", "102", "NA", "104", "-8", "99", "99", "99", "99", "99", "99", "1350"]
    problems = []
    for i, v in enumerate(raw, 1):
        try:
            x = float(v)
        except ValueError:
            problems.append(f"reading {i}: '{v}' is not a number")
            continue
        if x < 0:
            problems.append(f"reading {i}: {x:g} is negative, which is physically impossible")
        if x > 999:
            problems.append(f"reading {i}: {x:g} is above the 0 to 999 sensor range, likely a spike")
    run = [i for i in range(6, 12)]
    problems.append(f"readings {run[0]} to {run[-1]}: six identical values of 99, a sign of a stuck sensor")
    for p in problems:
        print("  -", p)
    good = [96, 102, 104]
    print(f"  Only {len(good)} of 12 readings are clearly usable, so no reliable average can be given")


if __name__ == "__main__":
    p1()
    p3()
    p4()
