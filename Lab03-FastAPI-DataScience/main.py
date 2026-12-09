"""
AirWatch NCR API: air quality analysis for Delhi NCR monitoring stations.

Run:   uvicorn main:app --reload
Docs:  http://127.0.0.1:8000/docs  (Swagger UI)  and  /redoc
Spec:  http://127.0.0.1:8000/openapi.json
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator, model_validator

import aqi

DATA_FILE = Path(__file__).parent / "data" / "ncr_air_quality.csv"
POLLUTANTS = {"pm25": "pm25_ugm3", "pm10": "pm10_ugm3", "no2": "no2_ugm3"}
LABELS = {"pm25": "PM2.5", "pm10": "PM10", "no2": "NO2"}

TAGS = [
    {"name": "General", "description": "Service information and health check."},
    {"name": "Dataset", "description": "Browse the hourly readings from the five NCR stations."},
    {"name": "Custom actions", "description": "The three data science actions: AQI calculation, "
                                              "sensor data quality check and trend test."},
    {"name": "Reports", "description": "All three actions combined for one station."},
]

app = FastAPI(
    title="AirWatch NCR API",
    version="1.0.0",
    description=("Calculates the Indian National Air Quality Index (CPCB method), checks sensor data "
                 "quality and tests for pollution trends, using hourly readings from five monitoring "
                 "stations in Delhi NCR (1 to 14 November 2026).\n\n"
                 "Neer Dwivedi (24215217) · Lab 3, BDA403-6N Agentic AI"),
    openapi_tags=TAGS,
)


def load_data(path: Path = DATA_FILE) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["date"] = df["timestamp"].str[:10]
    return df


DF = load_data()
STATION_IDS = sorted(DF["station_id"].unique())


# ---------------------------------------------------------------- error handling
@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    """Shorter 422 response: which field, and what is wrong with it."""
    errors = [{"field": ".".join(str(p) for p in e["loc"] if p != "body") or "body",
               "problem": e["msg"].removeprefix("Value error, ")}
              for e in exc.errors()]
    return JSONResponse(status_code=422, content={"error": "Invalid input", "details": errors})


@app.exception_handler(aqi.AnalysisError)
async def analysis_handler(request: Request, exc: aqi.AnalysisError):
    return JSONResponse(status_code=400, content={"error": "Cannot analyse this input", "details": str(exc)})


def get_station(station_id: str) -> pd.DataFrame:
    sid = station_id.upper()
    if sid not in STATION_IDS:
        raise HTTPException(404, detail=f"Unknown station '{station_id}'. Valid: {', '.join(STATION_IDS)}.")
    return DF[DF["station_id"] == sid].reset_index(drop=True)


# ---------------------------------------------------------------- request models
class AQIRequest(BaseModel):
    pm25: Optional[float] = Field(None, ge=0, le=2000, description="24-hour average PM2.5 in ug/m3")
    pm10: Optional[float] = Field(None, ge=0, le=3000, description="24-hour average PM10 in ug/m3")

    @model_validator(mode="after")
    def at_least_one(self):
        if self.pm25 is None and self.pm10 is None:
            raise ValueError("Give at least one of pm25 or pm10.")
        return self

    model_config = {"json_schema_extra": {"examples": [{"pm25": 152, "pm10": 298}]}}


class SensorCheckRequest(BaseModel):
    values: list[Optional[float]] = Field(..., min_length=1, max_length=5000,
                                          description="Hourly readings in time order; null for a missing hour")
    valid_max: float = Field(999, gt=0, description="Upper limit of the sensor's range")
    stuck_hours: int = Field(6, ge=3, le=48, description="Identical values in a row that count as a stuck sensor")
    spike_threshold: float = Field(6.0, ge=2, le=20, description="Robust standard deviations for a spike")

    model_config = {"json_schema_extra": {"examples": [{
        "values": [96, 102, None, 104, -8, 99, 99, 99, 99, 99, 99, 101, 1350, 97, 95]}]}}


class TrendRequest(BaseModel):
    values: list[float] = Field(..., min_length=1, max_length=1000, description="Daily values in time order")
    alpha: float = Field(0.05, gt=0, lt=0.5, description="Significance level")

    @field_validator("values")
    @classmethod
    def no_negatives(cls, v):
        if any(x < 0 for x in v):
            raise ValueError("Daily AQI or concentration values cannot be negative.")
        return v

    model_config = {"json_schema_extra": {"examples": [{
        "values": [216, 253, 283, 259, 162, 290, 301, 310, 294, 312, 313, 319, 318, 305]}]}}


# ---------------------------------------------------------------- general
@app.get("/", tags=["General"], summary="Welcome and list of endpoints")
def home():
    return {"service": "AirWatch NCR API", "docs": "/docs", "redoc": "/redoc", "openapi": "/openapi.json",
            "endpoints": ["/health", "/stations", "/readings", "/stations/{station_id}/daily",
                          "/actions/aqi", "/actions/sensor-check", "/actions/trend",
                          "/stations/{station_id}/report"]}


@app.get("/health", tags=["General"], summary="Health check")
def health():
    return {"status": "ok", "records": len(DF), "stations": len(STATION_IDS),
            "period": f"{DF['date'].min()} to {DF['date'].max()}"}


# ---------------------------------------------------------------- dataset
@app.get("/stations", tags=["Dataset"], summary="List the monitoring stations")
def stations():
    out = []
    for sid, g in DF.groupby("station_id"):
        out.append({"station_id": sid, "name": g["station_name"].iloc[0], "city": g["city"].iloc[0],
                    "readings": len(g), "mean_pm25": round(g["pm25_ugm3"].mean(), 1),
                    "mean_pm10": round(g["pm10_ugm3"].mean(), 1)})
    return out


@app.get("/readings", tags=["Dataset"], summary="Browse hourly readings with filters and paging")
def readings(station_id: Optional[str] = Query(None, description="e.g. AV, ITO, DW, GGN, NOI"),
             date: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD"),
             min_pm25: Optional[float] = Query(None, ge=0, description="Only readings at or above this PM2.5"),
             limit: int = Query(24, ge=1, le=500), offset: int = Query(0, ge=0)):
    df = get_station(station_id) if station_id else DF
    if date:
        df = df[df["date"] == date]
    if min_pm25 is not None:
        df = df[df["pm25_ugm3"] >= min_pm25]
    page = df.iloc[offset:offset + limit].drop(columns="date")
    return {"total": len(df), "offset": offset, "limit": limit, "records": page.to_dict(orient="records")}


@app.get("/stations/{station_id}/daily", tags=["Dataset"], summary="Daily averages and daily AQI for a station")
def daily(station_id: str, clean: bool = Query(True, description="Remove readings flagged by the sensor check first")):
    df = get_station(station_id)
    removed = 0
    if clean:
        check = aqi.sensor_check(df["pm25_ugm3"].tolist())
        bad = [f["index"] for f in check["flagged"]]
        removed = len(bad)
        df = df.drop(index=bad)
    rows = []
    for date, g in df.groupby("date"):
        pm25, pm10 = g["pm25_ugm3"].mean(), g["pm10_ugm3"].mean()
        result = aqi.calculate_aqi(max(pm25, 0), max(pm10, 0))
        rows.append({"date": date, "hours": len(g), "pm25": round(pm25, 1), "pm10": round(pm10, 1),
                     "aqi": result["aqi"], "category": result["category"],
                     "dominant": result["dominant_pollutant"],
                     "valid_day": len(g) >= 16})
    return {"station_id": station_id.upper(), "readings_removed": removed, "days": rows}


# ---------------------------------------------------------------- custom actions
@app.post("/actions/aqi", tags=["Custom actions"], summary="Custom action 1: calculate the AQI")
def action_aqi(body: AQIRequest):
    """Sub-index for each pollutant by linear interpolation inside its CPCB band, then
    AQI = the highest sub-index. Returns the category, dominant pollutant and health advice."""
    return aqi.calculate_aqi(body.pm25, body.pm10)


@app.post("/actions/sensor-check", tags=["Custom actions"], summary="Custom action 2: sensor data quality check")
def action_sensor_check(body: SensorCheckRequest):
    """Flags missing, negative, out-of-range, stuck and spike readings (Hampel filter),
    and compares the mean before and after removing them."""
    return aqi.sensor_check(body.values, body.valid_max, body.stuck_hours, spike_threshold=body.spike_threshold)


@app.post("/actions/trend", tags=["Custom actions"], summary="Custom action 3: trend test")
def action_trend(body: TrendRequest):
    """Least-squares slope per day and the Mann-Kendall test for a monotonic trend."""
    return aqi.trend_test(body.values, body.alpha)


# ---------------------------------------------------------------- report
@app.get("/stations/{station_id}/report", tags=["Reports"], summary="Full report for one station")
def report(station_id: str,
           pollutant: Literal["pm25", "pm10", "no2"] = Query("pm25", description="Pollutant for the sensor check")):
    """Sensor check -> daily AQI from clean data (days with fewer than 16 valid hours are
    skipped, as CPCB requires) -> trend test on the daily AQI -> recommendation."""
    df = get_station(station_id)
    check = aqi.sensor_check(df[POLLUTANTS[pollutant]].tolist())
    all_days = daily(station_id, clean=True)["days"]
    days = [d for d in all_days if d["valid_day"]]          # CPCB: at least 16 hours a day
    skipped = [d["date"] for d in all_days if not d["valid_day"]]
    series = [d["aqi"] for d in days]
    trend = aqi.trend_test(series)
    worst = max(days, key=lambda d: d["aqi"])
    severe_days = sum(d["category"] == "Severe" for d in days)

    actions = []
    if check["n_flagged"]:
        actions.append(f"Inspect the {LABELS[pollutant]} sensor: {check['n_flagged']} readings flagged "
                       f"({', '.join(f'{k} {v}' for k, v in check['counts'].items())}).")
    if trend["trend"] == "increasing":
        actions.append(f"Pollution is rising by about {trend['slope_per_day']:.1f} AQI points a day; "
                       "issue an early warning to schools and RWAs nearby.")
    elif trend["trend"] == "decreasing":
        actions.append("Air quality is improving; keep monitoring before relaxing any restrictions.")
    if severe_days:
        actions.append(f"{severe_days} Severe days (AQI above 400), the range in which GRAP Stage III "
                       "or IV restrictions apply in Delhi NCR.")
    if not actions:
        actions.append("No data problems and no significant trend; continue routine monitoring.")

    return {"station_id": station_id.upper(), "station": df["station_name"].iloc[0],
            "sensor_check": {k: check[k] for k in ("n_readings", "n_flagged", "counts", "percent_valid", "verdict")},
            "daily_aqi": {"valid_days": len(days), "days_skipped_under_16_hours": skipped,
                          "mean": round(sum(series) / len(series)), "worst_day": worst["date"],
                          "worst_aqi": worst["aqi"], "severe_days": severe_days,
                          "category_counts": pd.Series([d["category"] for d in days]).value_counts().to_dict()},
            "trend": trend, "recommended_actions": actions}
