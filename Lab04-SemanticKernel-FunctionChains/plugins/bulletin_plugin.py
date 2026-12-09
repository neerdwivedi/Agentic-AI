"""BulletinPlugin: turns analysed data into text people can act on."""
import json
from typing import Annotated

from semantic_kernel.functions import kernel_function

from .aqi_tables import ADVICE, category, sub_index
from .envelope import ChainInputError, pack, unpack


class BulletinPlugin:

    @kernel_function(name="write_bulletin",
                     description="Write a Markdown air quality bulletin for one station from its daily AQI.")
    def write_bulletin(self, data: Annotated[str, "aqi packet"]) -> Annotated[str, "bulletin packet"]:
        packet = unpack(data, ["aqi"], "write_bulletin")
        st, days = packet["station"], packet["days"]
        valid = [d for d in days if d["aqi"] is not None]
        latest, worst = valid[-1], max(valid, key=lambda d: d["aqi"])
        mean_aqi = round(sum(d["aqi"] for d in valid) / len(valid))
        counts = {}
        for d in valid:
            counts[d["category"]] = counts.get(d["category"], 0) + 1

        lines = [f"# Air quality bulletin: {st['name']} ({st['id']})", "",
                 f"**Latest day ({latest['date']}): AQI {latest['aqi']}, {latest['category']}** "
                 f"(dominant pollutant {latest['dominant']})", "",
                 f"Health advice: {ADVICE[latest['category']]}", "",
                 "| Date | PM2.5 | PM10 | Sub-index PM2.5 | Sub-index PM10 | AQI | Category |",
                 "|---|---|---|---|---|---|---|"]
        for d in days:
            if d["aqi"] is None:
                lines.append(f"| {d['date']} | {d['pm25']} | {d['pm10']} | - | - | - | "
                             f"Not reported ({min(d['hours_pm25'], d['hours_pm10'])} valid hours) |")
            else:
                lines.append(f"| {d['date']} | {d['pm25']} | {d['pm10']} | {d['si_pm25']} | {d['si_pm10']} "
                             f"| {d['aqi']} | {d['category']} |")
        lines += ["", f"Period mean AQI {mean_aqi} ({category(mean_aqi)}). Worst day {worst['date']} "
                      f"(AQI {worst['aqi']}). Days by category: "
                      + ", ".join(f"{k} {v}" for k, v in counts.items()) + "."]
        if packet["flag_counts"]:
            lines.append("Data quality: " + ", ".join(f"{k} {v}" for k, v in packet["flag_counts"].items())
                         + " values removed before averaging.")
        skipped = [d["date"] for d in days if d["aqi"] is None]
        if skipped:
            lines.append(f"Not reported (under 16 valid hours): {', '.join(skipped)}.")
        log = packet["log"] + ["write_bulletin: bulletin written"]
        lines += ["", "Processing log:"] + [f"{i}. {step}" for i, step in enumerate(log, 1)]
        return pack("bulletin", st, log, markdown="\n".join(lines), mean_aqi=mean_aqi,
                    latest=latest, worst=worst, category_counts=counts)

    @kernel_function(name="rank_stations",
                     description="Rank several stations by mean daily AQI from a list of aqi packets.")
    def rank_stations(self, data: Annotated[str, "JSON list of aqi packets"]) -> Annotated[str, "ranking packet"]:
        try:
            packets = [json.loads(p) if isinstance(p, str) else p for p in json.loads(data)]
        except (TypeError, json.JSONDecodeError):
            raise ChainInputError("rank_stations: input must be a JSON list of aqi packets.")
        if len(packets) < 2:
            raise ChainInputError("rank_stations: at least two stations are needed to rank.")
        rows = []
        for p in packets:
            if p.get("kind") != "aqi":
                raise ChainInputError(f"rank_stations: expects aqi packets, got '{p.get('kind')}'.")
            valid = [d for d in p["days"] if d["aqi"] is not None]
            mean_aqi = round(sum(d["aqi"] for d in valid) / len(valid))
            rows.append({"station": p["station"]["id"], "name": p["station"]["name"], "mean_aqi": mean_aqi,
                         "category": category(mean_aqi),
                         "severe_days": sum(d["category"] == "Severe" for d in valid),
                         "days_reported": len(valid),
                         "values_removed": sum(p["flag_counts"].values())})
        rows.sort(key=lambda r: r["mean_aqi"], reverse=True)
        for rank, r in enumerate(rows, 1):
            r["rank"] = rank
        table = ["| Rank | Station | Mean AQI | Category | Severe days | Days reported | Values removed |",
                 "|---|---|---|---|---|---|---|"]
        table += [f"| {r['rank']} | {r['name']} ({r['station']}) | {r['mean_aqi']} | {r['category']} | "
                  f"{r['severe_days']} | {r['days_reported']} | {r['values_removed']} |" for r in rows]
        return pack("ranking", {"id": "NCR", "name": "Delhi NCR network"},
                    [f"rank_stations: {len(rows)} stations ranked"], ranking=rows, markdown="\n".join(table))

    @kernel_function(name="peak_hours_advice",
                     description="Advice on the best and worst hours to be outdoors, from an hourly profile.")
    def peak_hours_advice(self, data: Annotated[str, "profile packet"]) -> Annotated[str, "advice packet"]:
        packet = unpack(data, ["profile"], "peak_hours_advice")
        prof = {p["hour"]: p["mean_pm25"] for p in packet["profile"]}
        peak, clean = packet["peak_hours"], packet["clean_hours"]
        ratio = prof[peak[0]] / prof[clean[0]]
        text = (f"{packet['station']['name']}: PM2.5 is highest around "
                f"{', '.join(f'{h:02d}:00' for h in peak)} (up to {prof[peak[0]]} ug/m3) and lowest around "
                f"{', '.join(f'{h:02d}:00' for h in clean)} ({prof[clean[0]]} ug/m3), "
                f"{ratio:.1f} times lower. Schedule outdoor activity, ventilation and school sports in the "
                f"cleaner hours. Even the cleanest hour is at a level that would be "
                f"{category(sub_index('pm25', prof[clean[0]]))} (sub-index {sub_index('pm25', prof[clean[0]])}) "
                f"if it lasted all day.")
        log = packet["log"] + ["peak_hours_advice: advice written"]
        return pack("advice", packet["station"], log, text=text, peak_hours=peak, clean_hours=clean)
