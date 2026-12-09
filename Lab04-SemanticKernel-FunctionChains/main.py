"""
AirWatch NCR: automated air quality workflow with Semantic Kernel function chains.

    python main.py                     full demonstration (all sections below)
    python main.py bulletin GGN        one daily bulletin for a station
    python main.py peak ITO            peak-hours advice for a station
    python main.py network             rank all five stations
"""
import asyncio
import json
import sys
import time

from service_wrapper import AirWatchPipeline, PipelineError

DATA = "data/ncr_air_quality.csv"
STATIONS = ["AV", "ITO", "DW", "GGN", "NOI"]


def heading(text):
    print("\n" + "=" * 90 + f"\n{text}\n" + "=" * 90)


async def show_setup(svc):
    heading("1. Kernel and registered functions")
    for name, desc in svc.functions():
        print(f"  {name:<28} {desc}")
    print("\nChains in pipelines.json:")
    for name, spec in svc.pipelines.items():
        print(f"  {name:<16} {spec['description']}")


async def individual_functions(svc):
    heading("2. Running functions one at a time (manual chaining)")
    step1 = await svc.call("ingest.load_station", file_path=DATA, station_id="NOI")
    print("load_station    ->", json.loads(step1)["log"][-1])
    step2 = await svc.call("quality.screen_readings", data=step1)
    print("screen_readings ->", json.loads(step2)["log"][-1])
    step3 = await svc.call("aqi.daily_averages", data=step2)
    first_day = json.loads(step3)["days"][0]
    print("daily_averages  ->", json.loads(step3)["log"][-1])
    print("                   first day:", first_day)
    step4 = await svc.call("aqi.daily_aqi", data=step3)
    d = json.loads(step4)["days"][0]
    print(f"daily_aqi       -> {d['date']}: sub-indices PM2.5 {d['si_pm25']}, PM10 {d['si_pm10']} "
          f"-> AQI {d['aqi']} {d['category']}")


async def chains(svc):
    heading("3. Chain 'daily_bulletin' (6 functions) for every station")
    for sid in STATIONS:
        r = await svc.run("daily_bulletin", file=DATA, station=sid)
        b = json.loads(r.output)
        print(f"  => {sid}: latest AQI {b['latest']['aqi']} {b['latest']['category']}, period mean {b['mean_aqi']}")
    print("\nBulletin for Gurugram (saved as outputs/daily_bulletin_ggn/bulletin.md):\n")
    print((svc.output_dir / "daily_bulletin_ggn" / "bulletin.md").read_text())

    heading("4. Chain 'peak_hours' (5 functions)")
    for sid in ["ITO", "AV"]:
        r = await svc.run("peak_hours", file=DATA, station=sid)
        print("  =>", json.loads(r.output)["text"])

    heading("5. Chain 'network_ranking' (daily_bulletin for 5 stations, then rank_stations)")
    await svc.run_network(DATA, STATIONS)


async def bad_inputs(svc):
    heading("6. Missing, incorrect and unexpected inputs")
    cases = [
        ("messy", "text, blanks, negative, 10-hour gap", {"file": "data/test_messy_DW.csv", "station": "DW"}),
        ("too_short", "only 12 hours of data", {"file": "data/test_too_short.csv", "station": "DW"}),
        ("all_stuck", "sensor stuck all day", {"file": "data/test_all_stuck.csv", "station": "DW"}),
        ("wrong_column", "wrong column name", {"file": "data/test_wrong_column.csv", "station": "DW"}),
        ("no_file", "file does not exist", {"file": "data/nope.csv", "station": "DW"}),
        ("bad_station", "unknown station", {"file": DATA, "station": "XYZ"}),
    ]
    for key, label, params in cases:
        r = await svc.run("daily_bulletin", run_name=f"error_cases/{key}", **params)
        if r.status == "completed":
            out = json.loads(r.output)
            print(f"  [{label}] completed. Reported days: "
                  + ", ".join(f"{d['date']} {d['aqi'] or 'not reported'}" for d in out_days(out)))
        else:
            print(f"  [{label}] stopped at {r.failed_step}: {r.error}")

    print("\nCalling functions in the wrong order:")
    raw = await svc.call("ingest.load_station", file_path=DATA, station_id="DW")
    for fn in ["aqi.daily_aqi", "bulletin.write_bulletin"]:
        try:
            await svc.call(fn, data=raw)
        except PipelineError as err:
            print(f"  {fn} on raw readings -> {err}")
    try:
        await svc.call("aqi.forecast", data=raw)
    except PipelineError as err:
        print(f"  aqi.forecast -> {err}")


def out_days(bulletin_packet):
    """Days table from a bulletin packet (the latest/worst entries are summaries)."""
    lines = [l for l in bulletin_packet["markdown"].splitlines() if l.startswith("| 20")]
    days = []
    for l in lines:
        cells = [c.strip() for c in l.strip("|").split("|")]
        days.append({"date": cells[0], "aqi": None if cells[5] == "-" else int(cells[5])})
    return days


async def manual_vs_chain(svc):
    heading("7. Manual steps vs the chain: same result, less code")
    t = time.perf_counter()
    data = await svc.call("ingest.load_station", file_path=DATA, station_id="DW")
    for fn in ["quality.screen_readings", "quality.fill_short_gaps", "aqi.daily_averages", "aqi.daily_aqi"]:
        data = await svc.call(fn, data=data)
    manual = [d["aqi"] for d in json.loads(data)["days"]]
    t_manual = time.perf_counter() - t
    quiet = AirWatchPipeline(verbose=False)
    t = time.perf_counter()
    r = await quiet.run("daily_bulletin", file=DATA, station="DW", save=False, stop_after="aqi.daily_aqi")
    chained = [d["aqi"] for d in json.loads(r.output)["days"]]
    print(f"  manual: 5 calls written by hand ({t_manual:.3f} s) | chain: 1 call ({time.perf_counter() - t:.3f} s)")
    print(f"  identical daily AQI values: {manual == chained}")
    print(f"  Dwarka daily AQI: {chained}")


async def demo():
    svc = AirWatchPipeline()
    for section in (show_setup, individual_functions, chains, bad_inputs, manual_vs_chain):
        await section(svc)


async def single(command, station=None):
    svc = AirWatchPipeline()
    if command == "network":
        await svc.run_network(DATA, STATIONS)
        return
    pipe = {"bulletin": "daily_bulletin", "peak": "peak_hours"}[command]
    r = await svc.run(pipe, file=DATA, station=station or "ITO")
    if r.status == "failed":
        print(f"Stopped at {r.failed_step}: {r.error}")
    else:
        out = json.loads(r.output)
        print("\n" + out.get("markdown", out.get("text", "")))


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        asyncio.run(demo())
    elif args[0] in ("bulletin", "peak", "network"):
        asyncio.run(single(args[0], args[1] if len(args) > 1 else None))
    else:
        print(__doc__)
