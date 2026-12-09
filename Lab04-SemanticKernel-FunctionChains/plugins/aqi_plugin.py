"""AQIPlugin: daily averages, daily AQI and the hour-of-day pollution profile."""
from typing import Annotated

import pandas as pd
from semantic_kernel.functions import kernel_function

from .aqi_tables import category, sub_index
from .envelope import ChainInputError, pack, unpack


class AQIPlugin:

    @kernel_function(name="daily_averages",
                     description="24-hour averages per day; a day needs at least min_hours valid hours.")
    def daily_averages(self,
                       data: Annotated[str, "screened or filled packet"],
                       min_hours: Annotated[int, "minimum valid hours for a day (CPCB: 16)"] = 16
                       ) -> Annotated[str, "daily packet"]:
        packet = unpack(data, ["screened", "filled"], "daily_averages")
        df = pd.DataFrame(packet["readings"])
        df["date"] = df["timestamp"].str[:10]
        for p in ("pm25", "pm10"):
            df[p] = pd.to_numeric(df[p], errors="coerce")
        days = []
        for date, g in df.groupby("date"):
            h25, h10 = int(g["pm25"].notna().sum()), int(g["pm10"].notna().sum())
            valid = min(h25, h10) >= int(min_hours)
            days.append({"date": date, "hours_pm25": h25, "hours_pm10": h10,
                         "pm25": round(g["pm25"].mean(), 1) if h25 else None,
                         "pm10": round(g["pm10"].mean(), 1) if h10 else None,
                         "valid": valid})
        n_valid = sum(d["valid"] for d in days)
        if n_valid == 0:
            raise ChainInputError(f"daily_averages: no day has {min_hours} or more valid hours, "
                                  "so no daily average can be reported.")
        log = packet["log"] + [f"daily_averages: {len(days)} days, {n_valid} with at least {min_hours} valid hours"]
        return pack("daily", packet["station"], log, days=days, flag_counts=packet["flag_counts"])

    @kernel_function(name="daily_aqi",
                     description="CPCB sub-indices for PM2.5 and PM10, the daily AQI, category and dominant pollutant.")
    def daily_aqi(self, data: Annotated[str, "daily packet"]) -> Annotated[str, "aqi packet"]:
        packet = unpack(data, ["daily"], "daily_aqi")
        days = []
        for d in packet["days"]:
            row = dict(d)
            if d["valid"]:
                s25, s10 = sub_index("pm25", d["pm25"]), sub_index("pm10", d["pm10"])
                row.update(si_pm25=s25, si_pm10=s10, aqi=max(s25, s10),
                           category=category(max(s25, s10)), dominant="PM2.5" if s25 >= s10 else "PM10")
            else:
                row.update(si_pm25=None, si_pm10=None, aqi=None, category="Not reported", dominant=None)
            days.append(row)
        valid = [d for d in days if d["aqi"] is not None]
        worst = max(valid, key=lambda d: d["aqi"])
        log = packet["log"] + [f"daily_aqi: mean AQI {round(sum(d['aqi'] for d in valid) / len(valid))}, "
                               f"worst {worst['aqi']} on {worst['date']}"]
        return pack("aqi", packet["station"], log, days=days, flag_counts=packet["flag_counts"])

    @kernel_function(name="hourly_profile",
                     description="Average PM2.5 for each hour of the day, to find the most and least polluted hours.")
    def hourly_profile(self, data: Annotated[str, "screened or filled packet"]) -> Annotated[str, "profile packet"]:
        packet = unpack(data, ["screened", "filled"], "hourly_profile")
        df = pd.DataFrame(packet["readings"])
        df["hour"] = df["timestamp"].str[11:13].astype(int)
        df["pm25"] = pd.to_numeric(df["pm25"], errors="coerce")
        prof = df.groupby("hour")["pm25"].mean().round(1)
        if prof.isna().all():
            raise ChainInputError("hourly_profile: no valid PM2.5 readings.")
        profile = [{"hour": int(h), "mean_pm25": None if pd.isna(v) else float(v)} for h, v in prof.items()]
        ranked = prof.dropna().sort_values()
        log = packet["log"] + [f"hourly_profile: peak at {int(ranked.index[-1]):02d}:00 "
                               f"({ranked.iloc[-1]}), cleanest at {int(ranked.index[0]):02d}:00 ({ranked.iloc[0]})"]
        return pack("profile", packet["station"], log, profile=profile,
                    peak_hours=[int(h) for h in ranked.index[-3:][::-1]],
                    clean_hours=[int(h) for h in ranked.index[:3]])
