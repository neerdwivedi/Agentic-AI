"""Automated tests for the AirWatch NCR API. Run: pytest -v"""
import pytest
from fastapi.testclient import TestClient

import aqi
import main

client = TestClient(main.app)


# ---------------------------------------------------------------- general and dataset
def test_home_and_health():
    assert client.get("/").json()["service"] == "AirWatch NCR API"
    h = client.get("/health").json()
    assert h == {"status": "ok", "records": 1680, "stations": 5, "period": "2026-11-01 to 2026-11-14"}


def test_stations_list():
    ids = [s["station_id"] for s in client.get("/stations").json()]
    assert ids == ["AV", "DW", "GGN", "ITO", "NOI"]


def test_readings_filters_and_paging():
    r = client.get("/readings", params={"station_id": "ito", "date": "2026-11-03", "limit": 5}).json()
    assert r["total"] == 24 and len(r["records"]) == 5
    assert all(x["station_id"] == "ITO" for x in r["records"])
    high = client.get("/readings", params={"min_pm25": 400}).json()
    assert all(x["pm25_ugm3"] >= 400 for x in high["records"])


def test_bad_date_format_is_422():
    r = client.get("/readings", params={"date": "03-11-2026"})
    assert r.status_code == 422 and r.json()["details"][0]["field"] == "query.date"


def test_unknown_station_is_404():
    r = client.get("/stations/XYZ/report")
    assert r.status_code == 404 and "Valid: AV" in r.json()["detail"]


# ---------------------------------------------------------------- action 1: AQI
@pytest.mark.parametrize("pm25,pm10,expected,cat,dom", [
    (152, 298, 325, "Very Poor", "PM2.5"),
    (268, 455, 431, "Severe", "PM10"),
    (84, 190, 180, "Moderate", "PM2.5"),
    (58, 112, 108, "Moderate", "PM10"),
    (30, 50, 50, "Good", "PM2.5"),          # band edge
    (500, 700, 500, "Severe", "PM2.5"),     # above the last band: capped at 500
])
def test_aqi_values(pm25, pm10, expected, cat, dom):
    r = client.post("/actions/aqi", json={"pm25": pm25, "pm10": pm10}).json()
    assert (r["aqi"], r["category"], r["dominant_pollutant"]) == (expected, cat, dom)


def test_aqi_one_pollutant_is_marked_indicative():
    r = client.post("/actions/aqi", json={"pm10": 120}).json()
    assert r["aqi"] == 113 and "indicative" in r["note"]


@pytest.mark.parametrize("body", [{}, {"pm25": -5}, {"pm25": "high"}])
def test_aqi_invalid_input_is_422(body):
    assert client.post("/actions/aqi", json=body).status_code == 422


# ---------------------------------------------------------------- action 2: sensor check
def test_sensor_check_finds_every_problem():
    values = [96, 102, None, 104, -8, 99, 99, 99, 99, 99, 99, 101, 1350, 97, 95]
    r = client.post("/actions/sensor-check", json={"values": values}).json()
    assert r["counts"] == {"missing": 1, "negative": 1, "stuck": 6, "out_of_range": 1}
    assert r["usable"] is False and r["mean_clean"] == 99.17


def test_spike_is_found_but_normal_variation_is_not():
    values = [100, 104, 98, 110, 107, 640, 103, 99, 112, 105, 101]
    r = aqi.sensor_check(values)
    assert [f["index"] for f in r["flagged"]] == [5]


def test_sensor_check_needs_enough_readings():
    r = client.post("/actions/sensor-check", json={"values": [1, 2, 3]})
    assert r.status_code == 400 and "At least 7" in r.json()["details"]


# ---------------------------------------------------------------- action 3: trend
def test_trend_increasing_and_decreasing():
    up = client.post("/actions/trend", json={"values": [100, 110, 108, 120, 125, 131, 140]}).json()
    assert up["trend"] == "increasing" and up["mann_kendall_s"] == 19
    down = aqi.trend_test([300, 290, 292, 270, 260, 250, 240])
    assert down["trend"] == "decreasing"


def test_trend_noise_is_not_significant():
    assert aqi.trend_test([200, 210, 195, 205, 200, 198, 207, 201])["trend"] == "no significant trend"


def test_trend_constant_values_is_400():
    r = client.post("/actions/trend", json={"values": [150, 150, 150, 150]})
    assert r.status_code == 400 and "identical" in r.json()["details"]


def test_trend_negative_values_are_422():
    assert client.post("/actions/trend", json={"values": [10, -2, 30, 40]}).status_code == 422


# ---------------------------------------------------------------- station reports (known behaviour)
def test_gurugram_sensor_faults_are_found():
    r = client.get("/stations/GGN/report").json()
    assert r["sensor_check"]["counts"] == {"negative": 1, "stuck": 10, "spike": 1}


def test_noida_is_worsening_and_dwarka_improving():
    assert client.get("/stations/NOI/report").json()["trend"]["trend"] == "increasing"
    assert client.get("/stations/DW/report").json()["trend"]["trend"] == "decreasing"


def test_anand_vihar_is_severe_and_ito_has_no_problems():
    av = client.get("/stations/AV/report").json()
    assert av["daily_aqi"]["severe_days"] >= 10
    ito = client.get("/stations/ITO/report").json()
    assert ito["sensor_check"]["n_flagged"] == 0 and ito["trend"]["trend"] == "no significant trend"


def test_daily_cleaning_changes_gurugram():
    raw = client.get("/stations/GGN/daily", params={"clean": False}).json()
    clean = client.get("/stations/GGN/daily").json()
    assert raw["readings_removed"] == 0 and clean["readings_removed"] == 12
    nov6 = next(d for d in clean["days"] if d["date"] == "2026-11-06")
    assert nov6["hours"] == 14 and nov6["valid_day"] is False      # 10 stuck hours removed
    report = client.get("/stations/GGN/report").json()["daily_aqi"]
    assert report["days_skipped_under_16_hours"] == ["2026-11-06"] and report["valid_days"] == 13


def test_openapi_spec_lists_custom_actions():
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/actions/aqi", "/actions/sensor-check", "/actions/trend"} <= set(paths)
