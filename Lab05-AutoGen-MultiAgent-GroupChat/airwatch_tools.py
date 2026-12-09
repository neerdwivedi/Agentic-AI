"""
Tools for the AirWatch NCR advisory team.

The data tools read data/ncr_air_quality.csv (hourly readings, five NCR stations,
1 to 14 November 2026), clean them, and return daily AQI, trends and sensor faults.
Every value they return is also written to a shared Board, so the Reviewer's
check_draft tool can verify that the numbers in the Writer's draft really came
from the data.

Tools never raise: a problem is returned as {"error": "..."} so the agent can explain it.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean, median

import pandas as pd

DATA_FILE = Path(__file__).resolve().parent / "data" / "ncr_air_quality.csv"
BANDS = {
    "pm25": [(0, 30, 0, 50), (30, 60, 50, 100), (60, 90, 100, 200), (90, 120, 200, 300),
             (120, 250, 300, 400), (250, 380, 400, 500)],
    "pm10": [(0, 50, 0, 50), (50, 100, 50, 100), (100, 250, 100, 200), (250, 350, 200, 300),
             (350, 430, 300, 400), (430, 510, 400, 500)],
}
CATEGORIES = [(50, "Good"), (100, "Satisfactory"), (200, "Moderate"), (300, "Poor"),
              (400, "Very Poor"), (500, "Severe")]
ACTIVITIES = ["walk", "run", "cycling", "outdoor sports", "school assembly", "commute"]


# ---------------------------------------------------------------- calculations
def sub_index(pollutant, c):
    for blo, bhi, ilo, ihi in BANDS[pollutant]:
        if c <= bhi:
            return math.floor((ihi - ilo) / (bhi - blo) * (c - blo) + ilo + 0.5)
    return 500


def category(aqi):
    return next(name for top, name in CATEGORIES if aqi <= top)


def fault_mask(values, valid_max=999.0, stuck_hours=6, window=7):
    """Reason for each bad hourly value (None = fine): negative, out of range, stuck, spike."""
    n, reasons = len(values), [None] * len(values)
    for i, v in enumerate(values):
        if pd.isna(v):
            reasons[i] = "missing"
        elif v < 0:
            reasons[i] = "negative"
        elif v > valid_max:
            reasons[i] = "out of range"
    i = 0
    while i < n:                                     # runs of identical values
        j = i
        while j + 1 < n and values[j + 1] == values[i]:
            j += 1
        if j - i + 1 >= stuck_hours:
            for k in range(i, j + 1):
                reasons[k] = reasons[k] or "stuck"
        i = j + 1
    half = window // 2
    for i in range(n):                               # spikes: far from the local median AND > 2x it
        if reasons[i]:
            continue
        neigh = [values[k] for k in range(max(0, i - half), min(n, i + half + 1)) if k != i and not reasons[k]]
        if len(neigh) < 3:
            continue
        med = median(neigh)
        robust_sd = max(1.4826 * median(abs(x - med) for x in neigh), 0.05 * med, 1.0)
        if abs(values[i] - med) > 6 * robust_sd and (values[i] > 2 * med or values[i] < 0.5 * med):
            reasons[i] = "spike"
    return reasons


@dataclass
class Board:
    """Shared record of everything the tools returned and every draft the Writer produced."""
    facts: list = field(default_factory=list)      # numbers returned by data tools
    drafts: list = field(default_factory=list)     # Writer's messages, in order
    faults_found: dict = field(default_factory=dict)

    def record(self, *values):
        for v in values:
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                self.facts.append(round(float(v), 1))


class AirWatchTools:
    """The tool functions, bound to one dataset and one Board."""

    def __init__(self, board: Board | None = None, data_file: Path = DATA_FILE):
        self.board = board or Board()
        self.df = pd.read_csv(data_file)
        self.df["date"] = self.df["timestamp"].str[:10]
        self.stations = {sid: g["station_name"].iloc[0] + ", " + g["city"].iloc[0]
                         for sid, g in self.df.groupby("station_id")}
        self.first, self.last = self.df["date"].min(), self.df["date"].max()

    # ------------------------------------------------------------ helpers
    def _station(self, station_id):
        sid = str(station_id).strip().upper()
        if sid not in self.stations:
            raise ValueError(f"Unknown station '{station_id}'. Available: "
                             + ", ".join(f"{k} ({v})" for k, v in self.stations.items()) + ".")
        return sid

    def _clean(self, sid):
        g = self.df[self.df["station_id"] == sid].reset_index(drop=True).copy()
        for p in ("pm25_ugm3", "pm10_ugm3"):
            reasons = fault_mask(g[p].tolist())
            g[p + "_reason"] = reasons
            g.loc[[r is not None for r in reasons], p] = float("nan")
        return g

    def _daily(self, sid):
        g = self._clean(sid)
        rows = []
        for date, d in g.groupby("date"):
            hours = int(min(d["pm25_ugm3"].notna().sum(), d["pm10_ugm3"].notna().sum()))
            if hours < 16:
                rows.append({"date": date, "valid_hours": hours, "aqi": None,
                             "category": "not reported (under 16 valid hours)"})
                continue
            pm25, pm10 = d["pm25_ugm3"].mean(), d["pm10_ugm3"].mean()
            s25, s10 = sub_index("pm25", pm25), sub_index("pm10", pm10)
            rows.append({"date": date, "valid_hours": hours, "pm25": round(float(pm25), 1), "pm10": round(float(pm10), 1),
                         "aqi": max(s25, s10), "category": category(max(s25, s10)),
                         "dominant": "PM2.5" if s25 >= s10 else "PM10"})
        return rows

    # ------------------------------------------------------------ tools for the agents
    def list_stations(self) -> dict:
        """List the monitoring stations and the period covered by the data."""
        return {"stations": self.stations, "first_date": self.first, "last_date": self.last}

    def daily_aqi(self, station_id: str, start_date: str, end_date: str) -> dict:
        """Daily National AQI (CPCB method, cleaned data) for one station between two dates (YYYY-MM-DD)."""
        try:
            sid = self._station(station_id)
            for d in (start_date, end_date):
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d)):
                    raise ValueError(f"Date '{d}' must be in YYYY-MM-DD form.")
            if start_date > end_date:
                raise ValueError("start_date is after end_date.")
            if end_date < self.first or start_date > self.last:
                raise ValueError(f"No data for {start_date} to {end_date}. Data covers {self.first} to {self.last}.")
            days = [r for r in self._daily(sid) if start_date <= r["date"] <= end_date]
            reported = [r["aqi"] for r in days if r["aqi"] is not None]
            out = {"station": sid, "name": self.stations[sid], "days": days}
            if reported:
                out.update(mean_aqi=int(round(mean(reported))), max_aqi=max(reported), min_aqi=min(reported),
                           mean_category=category(round(mean(reported))))
                self.board.record(out["mean_aqi"], out["max_aqi"], out["min_aqi"])
            for r in days:
                self.board.record(r["aqi"], r.get("pm25"), r.get("pm10"), r["valid_hours"])
            return out
        except ValueError as err:
            return {"error": str(err)}

    def trend_summary(self, station_id: str) -> dict:
        """Is the daily AQI rising or falling over the whole period? (least-squares slope and Mann-Kendall test)"""
        try:
            sid = self._station(station_id)
        except ValueError as err:
            return {"error": str(err)}
        y = [r["aqi"] for r in self._daily(sid) if r["aqi"] is not None]
        n, xs = len(y), list(range(len(y)))
        slope = sum((x - mean(xs)) * (v - mean(y)) for x, v in zip(xs, y)) / sum((x - mean(xs)) ** 2 for x in xs)
        s = sum((y[j] > y[i]) - (y[j] < y[i]) for i in range(n) for j in range(i + 1, n))
        z = 0.0 if s == 0 else (s - (1 if s > 0 else -1)) / math.sqrt(n * (n - 1) * (2 * n + 5) / 18)
        p = math.erfc(abs(z) / math.sqrt(2))
        trend = ("increasing (getting worse)" if s > 0 else "decreasing (improving)") if p < 0.05 else "no significant trend"
        out = {"station": sid, "days": n, "slope_aqi_per_day": round(slope, 1), "p_value": round(p, 4),
               "trend": trend, "first_day_aqi": y[0], "last_day_aqi": y[-1]}
        self.board.record(out["slope_aqi_per_day"], y[0], y[-1], n)
        return out

    def sensor_faults(self, station_id: str) -> dict:
        """Count hourly readings removed as faulty (negative, out of range, stuck sensor, spike)."""
        try:
            sid = self._station(station_id)
        except ValueError as err:
            return {"error": str(err)}
        g = self._clean(sid)
        counts = {}
        for p in ("pm25_ugm3", "pm10_ugm3"):
            for r in g[p + "_reason"].dropna():
                counts[r] = counts.get(r, 0) + 1
        total = sum(counts.values())
        self.board.faults_found[sid] = total
        self.board.record(total, *counts.values())
        return {"station": sid, "faulty_readings": total, "by_reason": counts,
                "note": "No problems found." if not total else
                        "Faulty readings were removed before averaging; this must be mentioned in any advisory."}

    def activity_advice(self, aqi: int, activity: str, sensitive: bool = False) -> dict:
        """Should an outdoor activity go ahead at this AQI? sensitive = children, elderly, asthma, heart or lung disease."""
        try:
            aqi = int(aqi)
        except (TypeError, ValueError):
            return {"error": f"aqi must be a whole number, got {aqi!r}."}
        if not 0 <= aqi <= 500:
            return {"error": "aqi must be between 0 and 500."}
        if activity not in ACTIVITIES:
            return {"error": f"activity must be one of: {', '.join(ACTIVITIES)}."}
        strenuous = activity in {"run", "cycling", "outdoor sports"}
        if aqi <= 100:
            decision = "go ahead"
        elif aqi <= 200:
            decision = "avoid" if (sensitive and strenuous) else "limit" if strenuous else "go ahead"
        elif aqi <= 300:
            decision = "move indoors" if (strenuous or sensitive) else "limit"
        elif aqi <= 400:
            decision = "limit" if (activity == "commute" and not sensitive) else "avoid"
        else:
            decision = "avoid"
        return {"aqi": aqi, "category": category(aqi), "activity": activity,
                "sensitive_group": bool(sensitive), "decision": decision}

    def check_draft(self, max_words: int = 200) -> dict:
        """Check the Writer's latest draft: word count, source line, data-quality note and unverified numbers."""
        if not self.board.drafts:
            return {"error": "No draft from the Writer yet."}
        text = self.board.drafts[-1]
        body = "\n".join(l for l in text.splitlines() if not l.lower().startswith("source:"))
        words = len(re.findall(r"[A-Za-z0-9.%-]+", body))
        numbers = {float(x) for x in re.findall(r"(?<![\d-])\d{2,3}(?:\.\d)?(?![\d-])", body)}
        known = set(self.board.facts) | {51.0, 62.0, 2026.0}           # station names and the year
        unverified = sorted(x for x in numbers if x >= 50 and x not in known)
        needs_fault_note = any(self.board.faults_found.values())
        mentions_faults = bool(re.search(r"sensor|faulty|data quality|removed", text, re.I))
        checks = {
            "word_count": words, "max_words": int(max_words), "within_word_limit": words <= int(max_words),
            "has_source_line": any(l.lower().startswith("source:") for l in text.splitlines()),
            "unverified_numbers": unverified,
            "sensor_faults_need_mention": needs_fault_note,
            "sensor_faults_mentioned": mentions_faults,
        }
        problems = []
        if not checks["within_word_limit"]:
            problems.append(f"too long: {words} words, limit {max_words}")
        if not checks["has_source_line"]:
            problems.append("no 'Source:' line at the end")
        if unverified:
            problems.append(f"numbers not found in any tool result: {unverified}")
        if needs_fault_note and not mentions_faults:
            problems.append("sensor faults were found but the draft does not mention them")
        checks["problems"] = problems
        checks["all_checks_passed"] = not problems
        return checks

    def for_agent(self, role):
        """The tool list each agent is given."""
        return {"Analyst": [self.list_stations, self.daily_aqi, self.trend_summary, self.sensor_faults],
                "HealthAdvisor": [self.activity_advice],
                "Reviewer": [self.check_draft]}.get(role, [])
