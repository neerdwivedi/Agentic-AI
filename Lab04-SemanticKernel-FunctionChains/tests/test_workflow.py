"""Tests for the plugins, the data flow between steps and the error handling. Run: pytest -q"""
import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plugins import AQIPlugin, BulletinPlugin, ChainInputError, IngestPlugin, QualityPlugin  # noqa: E402
from plugins.aqi_tables import sub_index  # noqa: E402
from service_wrapper import AirWatchPipeline, PipelineError  # noqa: E402

DATA = str(ROOT / "data" / "ncr_air_quality.csv")
run = asyncio.run


@pytest.fixture
def svc(tmp_path):
    return AirWatchPipeline(output_dir=tmp_path, verbose=False)


def readings_packet(values25, values10=None, start_day=1):
    values10 = values10 or [200 + i % 7 for i in range(len(values25))]   # varied, so never 'stuck'
    rows = [{"timestamp": f"2026-11-{start_day + i // 24:02d} {i % 24:02d}:00", "pm25": str(a), "pm10": str(b)}
            for i, (a, b) in enumerate(zip(values25, values10))]
    return json.dumps({"kind": "readings", "station": {"id": "T", "name": "Test"}, "log": [], "readings": rows})


# ---------------------------------------------------------------- AQI table
@pytest.mark.parametrize("pollutant,c,expected", [
    ("pm25", 30, 50), ("pm25", 152, 325), ("pm25", 268, 414), ("pm25", 400, 500),
    ("pm10", 298, 248), ("pm10", 455, 431), ("pm10", 100, 100),
])
def test_sub_index(pollutant, c, expected):
    assert sub_index(pollutant, c) == expected


# ---------------------------------------------------------------- individual functions
def test_load_station():
    p = json.loads(IngestPlugin().load_station(DATA, "ggn"))
    assert p["kind"] == "readings" and len(p["readings"]) == 336 and p["station"]["id"] == "GGN"


def test_screen_finds_gurugram_faults():
    p = json.loads(QualityPlugin().screen_readings(IngestPlugin().load_station(DATA, "GGN")))
    assert p["flag_counts"] == {"stuck sensor": 10, "negative": 1, "spike": 1}


def test_screen_handles_text_and_blanks():
    values = [100, 104, "NA", 98, "", -3, 101, 99, 97, 103, 1500, 100]
    p = json.loads(QualityPlugin().screen_readings(readings_packet(values)))
    assert p["flag_counts"] == {"not a number": 1, "missing": 1, "negative": 1, "out of range": 1}


def test_normal_day_night_variation_is_not_a_spike():
    values = [150, 160, 170, 175, 168, 150, 130, 110, 95, 85, 80, 82, 90, 105, 125, 140]
    p = json.loads(QualityPlugin().screen_readings(readings_packet(values)))
    assert p["flag_counts"] == {}


def test_fill_short_gaps_only():
    values = [100, None, 110, 120, None, None, None, 140, 150]
    screened = QualityPlugin().screen_readings(readings_packet([("" if v is None else v) for v in values]))
    filled = json.loads(QualityPlugin().fill_short_gaps(screened, max_gap=2))
    pm25 = [r["pm25"] for r in filled["readings"]]
    assert pm25[1] == 105.0 and pm25[4:7] == [None, None, None]


def test_daily_aqi_from_known_averages():
    daily = json.dumps({"kind": "daily", "station": {"id": "T", "name": "T"}, "log": [], "flag_counts": {},
                        "days": [{"date": "2026-11-01", "hours_pm25": 24, "hours_pm10": 24,
                                  "pm25": 152, "pm10": 298, "valid": True}]})
    d = json.loads(AQIPlugin().daily_aqi(daily))["days"][0]
    assert (d["si_pm25"], d["si_pm10"], d["aqi"], d["category"], d["dominant"]) == (325, 248, 325, "Very Poor", "PM2.5")


def test_day_with_too_few_hours_is_not_reported():
    values = [120] * 24 + [130] * 10          # day 2 has only 10 hours
    screened = QualityPlugin().screen_readings(readings_packet(values, [200 + i % 5 for i in range(34)]), stuck_hours=48)
    days = json.loads(AQIPlugin().daily_averages(screened))["days"]
    assert [d["valid"] for d in days] == [True, False]


# ---------------------------------------------------------------- chains and data flow
def test_bulletin_chain_passes_each_output_to_the_next(svc):
    r = run(svc.run("daily_bulletin", file=DATA, station="NOI"))
    assert r.status == "completed"
    assert [s.output_kind for s in r.steps] == ["readings", "screened", "filled", "daily", "aqi", "bulletin"]
    final = json.loads(r.output)
    assert len(final["log"]) == 6                          # every step left its line in the packet


def test_chain_saves_every_intermediate_result(svc, tmp_path):
    run(svc.run("daily_bulletin", file=DATA, station="DW"))
    saved = sorted(p.name for p in (tmp_path / "daily_bulletin_dw").iterdir())
    assert saved[0] == "bulletin.md" and len(saved) == 7


def test_gurugram_day_with_stuck_sensor_is_skipped(svc):
    r = run(svc.run("daily_bulletin", file=DATA, station="GGN", save=False))
    md = json.loads(r.output)["markdown"]
    assert "2026-11-06" in md and "Not reported (14 valid hours)" in md


def test_peak_hours_finds_ito_evening_peak(svc):
    r = run(svc.run("peak_hours", file=DATA, station="ITO", save=False))
    assert {21, 22} & set(json.loads(r.output)["peak_hours"])


def test_network_ranking_order(svc):
    r = run(svc.run_network(DATA, ["NOI", "AV", "ITO"], save=False))
    ranking = json.loads(r.output)["ranking"]
    assert [x["station"] for x in ranking] == ["AV", "ITO", "NOI"]


def test_manual_and_chained_results_match(svc):
    data = run(svc.call("ingest.load_station", file_path=DATA, station_id="AV"))
    for fn in ["quality.screen_readings", "quality.fill_short_gaps", "aqi.daily_averages", "aqi.daily_aqi"]:
        data = run(svc.call(fn, data=data))
    chained = run(svc.run("daily_bulletin", file=DATA, station="AV", save=False, stop_after="aqi.daily_aqi"))
    assert json.loads(data)["days"] == json.loads(chained.output)["days"]


# ---------------------------------------------------------------- errors
@pytest.mark.parametrize("file,station,step,message", [
    ("data/nope.csv", "DW", "ingest.load_station", "not found"),
    ("data/test_wrong_column.csv", "DW", "ingest.load_station", "missing: pm25_ugm3"),
    (DATA, "XYZ", "ingest.load_station", "no readings for station"),
    ("data/test_too_short.csv", "DW", "aqi.daily_averages", "no day has 16"),
    ("data/test_all_stuck.csv", "DW", "aqi.daily_averages", "no day has 16"),
])
def test_chain_stops_at_the_failing_step(svc, file, station, step, message):
    path = file if file == DATA else str(ROOT / file)
    r = run(svc.run("daily_bulletin", file=path, station=station, save=False))
    assert r.status == "failed" and r.failed_step == step and message in r.error


def test_wrong_order_is_explained(svc):
    raw = run(svc.call("ingest.load_station", file_path=DATA, station_id="DW"))
    with pytest.raises(PipelineError, match="expects daily data, got 'readings'"):
        run(svc.call("aqi.daily_aqi", data=raw))


def test_unknown_function_and_pipeline(svc):
    with pytest.raises(PipelineError, match="Unknown function"):
        run(svc.call("aqi.forecast", data="{}"))
    with pytest.raises(PipelineError, match="No step chain"):
        run(svc.run("weekly_forecast", file=DATA, station="DW"))


def test_missing_parameter(svc):
    with pytest.raises(PipelineError, match="Parameter 'station'"):
        run(svc.run("daily_bulletin", file=DATA))


def test_rank_needs_two_stations():
    with pytest.raises(ChainInputError, match="at least two"):
        BulletinPlugin().rank_stations("[]")
