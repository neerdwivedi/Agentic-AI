# Lab 4: Semantic Kernel Service Wrapper with Function Chains

**AirWatch NCR daily bulletin: an automated air quality workflow built with Microsoft Semantic Kernel**

| | |
|---|---|
| Student | Neer Dwivedi |
| Registration number | 24215217 |
| Programme | B.Sc. Data Science, Third Year |
| Course | BDA403-6N Agentic AI, Lab 4 |
| Framework | Microsoft Semantic Kernel (Python), pandas |
| API keys | None needed: all functions are native Python |

---

## 1. Problem statement and objectives

A daily air quality bulletin for a monitoring station needs several steps, always in the same order: load the hourly readings, throw out readings from a faulty sensor, fill short gaps, average each day (only if there are enough valid hours), convert the averages into the National AQI, and write it up with health advice. Doing this by hand for five stations every day is slow, and it is easy to skip a step (for example, averaging before removing a stuck sensor's readings, which gives a wrong AQI).

This project automates the workflow with **Semantic Kernel function chains**: each step is a reusable kernel function, and a service wrapper runs them in sequence, passing each function's output to the next.

**Objectives**
- Initialise a Semantic Kernel instance and register native Python functions as plugins with `@kernel_function`.
- Build a service wrapper that runs single functions and whole chains, saves intermediate results and handles errors.
- Implement three chains, the main one with six sequential functions.
- Validate inputs at every step and stop a chain with a clear message when something is wrong.
- Test with normal, messy, incomplete and invalid inputs.

## 2. Dataset

`data/ncr_air_quality.csv`: 1,680 hourly readings (PM2.5, PM10, NO2 in ug/m3) from five Delhi NCR stations, 1 to 14 November 2026. It is simulated by `data/generate_data.py` with a fixed seed, so each station has a known behaviour to check the workflow against:

| Station | Built-in behaviour |
|---|---|
| AV Anand Vihar | Very high pollution all fortnight |
| ITO | High, with evening traffic peaks |
| DW Dwarka Sector 8 | Steadily improving |
| GGN Sector 51, Gurugram | Sensor faults: stuck for 10 hours, one negative value, one spike of 985 |
| NOI Sector 62, Noida | Steadily worsening |

`data/make_test_files.py` creates four small files with problems for testing: `test_messy_DW.csv` (text values, blanks, a negative, a 10-hour gap), `test_too_short.csv` (12 hours), `test_all_stuck.csv` (one value all day) and `test_wrong_column.csv`.

## 3. Installation and execution

```bash
git clone https://github.com/<your-username>/Agentic-AI-Lab-Portfolio.git
cd Agentic-AI-Lab-Portfolio/Lab04-SemanticKernel-FunctionChains
pip install -r requirements.txt

python main.py                  # full demonstration (sections 1 to 7)
python main.py bulletin GGN     # one bulletin for a station
python main.py peak ITO         # best and worst hours to be outdoors
python main.py network          # rank all five stations
python -m pytest -q tests       # 29 tests
```

## 4. Project structure

```
Lab04-SemanticKernel-FunctionChains/
├── main.py               demonstration and command line
├── service_wrapper.py    AirWatchPipeline: kernel, plugins, chains, saving, errors
├── pipelines.json        the three function chains, defined as data
├── plugins/
│   ├── envelope.py       the JSON "packet" passed between functions
│   ├── aqi_tables.py     CPCB breakpoints, categories and health advice
│   ├── ingest_plugin.py  load_station
│   ├── quality_plugin.py screen_readings, fill_short_gaps
│   ├── aqi_plugin.py     daily_averages, daily_aqi, hourly_profile
│   └── bulletin_plugin.py write_bulletin, rank_stations, peak_hours_advice
├── data/                 dataset, generator and test files
├── outputs/              every intermediate and final result of the last run
├── tests/test_workflow.py
├── chain_diagram.png
├── screenshots/
└── reflection.md
```

## 5. The functions

Nine native functions in four plugins, each registered with `@kernel_function`:

| Plugin.function | Input | Output | What it does |
|---|---|---|---|
| `ingest.load_station` | CSV path, station id | `readings` | Loads one station's hourly readings; checks the file, the columns and the station id |
| `quality.screen_readings` | `readings` | `screened` | Blanks out values that are missing, not a number, negative, above 999, stuck (6+ identical hours) or spikes (rolling median and MAD rule) and lists every one |
| `quality.fill_short_gaps` | `screened` | `filled` | Fills gaps of up to 2 hours by straight-line interpolation; longer gaps stay empty |
| `aqi.daily_averages` | `screened` or `filled` | `daily` | 24-hour averages; a day counts only with at least 16 valid hours (CPCB rule) |
| `aqi.daily_aqi` | `daily` | `aqi` | CPCB sub-indices for PM2.5 and PM10, AQI (the higher one), category, dominant pollutant |
| `aqi.hourly_profile` | `screened` or `filled` | `profile` | Mean PM2.5 for each hour of the day, peak and cleanest hours |
| `bulletin.write_bulletin` | `aqi` | `bulletin` | Markdown bulletin: latest AQI, advice, daily table, data quality and processing log |
| `bulletin.peak_hours_advice` | `profile` | `advice` | When to schedule outdoor activity |
| `bulletin.rank_stations` | list of `aqi` | `ranking` | Ranks stations by mean daily AQI |

**AQI formula (CPCB):** for a 24-hour average C in the band [BLo, BHi] whose index band is [ILo, IHi], sub-index = (IHi - ILo) / (BHi - BLo) x (C - BLo) + ILo. The AQI is the highest sub-index.

## 6. Function chain and data flow

![Chain diagram](chain_diagram.png)

Every function returns one JSON text, a **packet**, and the next function receives it as its `data` argument:

```json
{"kind": "daily", "station": {"id": "NOI", "name": "Sector 62"},
 "log": ["load_station: 336 hourly readings, ...", "screen_readings: 0 values blanked (none)",
         "daily_averages: 14 days, 14 with at least 16 valid hours"],
 "days": [{"date": "2026-11-01", "hours_pm25": 24, "hours_pm10": 24, "pm25": 94.8, "pm10": 165.3, "valid": true}, ...]}
```

- `kind` tells the next function what it is receiving. Each function lists the kinds it accepts, so calling them in the wrong order gives a clear message instead of a crash deep inside pandas.
- `log` grows by one line per step, so the final bulletin carries the full history of how it was produced.

**The three chains** are defined in `pipelines.json`, not in Python:

| Chain | Steps |
|---|---|
| `daily_bulletin` | load_station → screen_readings → fill_short_gaps → daily_averages → daily_aqi → write_bulletin (6 functions) |
| `peak_hours` | load_station → screen_readings → fill_short_gaps → hourly_profile → peak_hours_advice (5 functions) |
| `network_ranking` | `daily_bulletin` up to `daily_aqi` for each station, then rank_stations on all the results |

## 7. The service wrapper

`AirWatchPipeline` in `service_wrapper.py`:

| Method | What it does |
|---|---|
| `__init__` | Creates the `Kernel`, registers the four plugins under the names `ingest`, `quality`, `aqi`, `bulletin`, loads `pipelines.json` |
| `functions()` | Lists every registered kernel function with its description |
| `call("plugin.function", **args)` | Runs one function through `kernel.invoke()` with `KernelArguments`; unknown names and plugin errors become a `PipelineError` |
| `run(pipeline, **params)` | Runs a chain: fills `{file}` and `{station}` into the step arguments, passes each output to the next step as `data`, times each step, prints a one-line summary and saves the packet to `outputs/<run>/stepN_<function>.json` |
| `run_network(file, stations)` | Fan-out and combine: runs the first chain for each station, skips any that fail, then ranks the rest |

When a step fails, the chain stops and the result records **which step failed and why**. Semantic Kernel wraps plugin exceptions in its own, so the wrapper follows the exception chain back to the original message.

## 8. Sample inputs and outputs

**Individual function** (`daily_aqi` on Noida, 1 November): PM2.5 94.8, PM10 165.3 → sub-indices 216 and 144 → **AQI 216, Poor**, dominant PM2.5.

**Chain `daily_bulletin` for Gurugram** (`outputs/daily_bulletin_ggn/`):

```
step 1 ingest.load_station      -> readings | 336 hourly readings, 2026-11-01 00:00 to 2026-11-14 23:00
step 2 quality.screen_readings  -> screened | 12 values blanked (stuck sensor 10, negative 1, spike 1)
step 3 quality.fill_short_gaps  -> filled   | 2 values filled (gaps of 2 h or less)
step 4 aqi.daily_averages       -> daily    | 14 days, 13 with at least 16 valid hours
step 5 aqi.daily_aqi            -> aqi      | mean AQI 272, worst 301 on 2026-11-04
step 6 bulletin.write_bulletin  -> bulletin | bulletin written
```

The single-hour faults (negative, spike) were filled from their neighbours; the 10-hour stuck period was too long to fill, which left 6 November with 14 valid hours, so the bulletin reports that day as "Not reported" instead of averaging incomplete data.

**Chain `peak_hours` for ITO:** PM2.5 is highest around 22:00, 21:00 and 05:00 (up to 274.2 ug/m3) and lowest around 16:00 (130.3), 2.1 times lower. Even the cleanest hour would be Very Poor if it lasted all day.

**Chain `network_ranking`:**

| Rank | Station | Mean AQI | Category | Severe days | Days reported | Values removed |
|---|---|---|---|---|---|---|
| 1 | Anand Vihar (AV) | 475 | Severe | 13 | 14 | 0 |
| 2 | ITO (ITO) | 364 | Very Poor | 0 | 14 | 0 |
| 3 | Dwarka Sector 8 (DW) | 285 | Poor | 0 | 14 | 0 |
| 4 | Sector 62 (NOI) | 281 | Poor | 0 | 14 | 0 |
| 5 | Sector 51 (GGN) | 272 | Poor | 0 | 13 | 12 |

The full console output of the last run is in `outputs/demo_run_log.txt`.

## 9. Testing results

**Different inputs** (section 6 of `main.py`):

| Input | Result |
|---|---|
| Messy file: "NA", blank, "error", -15, a 10-hour gap | Completed. 14 values blanked, 4 filled; day 2 kept with exactly 16 valid hours |
| Only 12 hours of data | Stopped at `aqi.daily_averages`: no day has 16 or more valid hours |
| Sensor stuck all day | Stopped at `aqi.daily_averages` (all 24 hours blanked as stuck) |
| Wrong column name | Stopped at `ingest.load_station`: column(s) missing: pm25_ugm3 |
| File does not exist | Stopped at `ingest.load_station`: file not found |
| Unknown station XYZ | Stopped at `ingest.load_station`, listing the valid stations |
| `daily_aqi` called on raw readings | "expects daily data, got 'readings'. Check the order of the chain." |
| Function `aqi.forecast` | "Unknown function", with the list of available ones |

**Manual vs chain** (section 7): running the five functions by hand and running the chain gave identical daily AQI values for Dwarka. The chain needs one call instead of five hand-written ones, saves every step automatically and stops cleanly on errors.

**Automated tests:** `tests/test_workflow.py`, **29 tests, all passing**: AQI sub-indices at known values and band edges, each function alone, the Gurugram faults, text and blank handling, normal day-night variation not flagged as spikes, gap filling limits, the 16-hour rule, the order of packet kinds through a chain, saving of intermediate results, ITO's evening peak, the ranking order, manual = chained results, and every error case.

## 10. Limitations and improvements

- The AQI uses PM2.5 and PM10 only; the official index uses up to eight pollutants.
- Spike and stuck-sensor thresholds were tuned on this dataset.
- Chains are linear; a step cannot branch on a condition (for example, "if more than 20% of values were removed, stop and alert").
- Possible extensions: a semantic function (LLM) that writes the bulletin in Hindi, a trend step, serving the chains through the FastAPI service from Lab 3.

## 11. Learning outcomes

- Semantic Kernel turns ordinary Python methods into named, described functions that a kernel (and later an AI planner) can discover and call.
- Function chaining makes the order of a workflow explicit and repeatable; keeping the chains in a JSON file separates *what* runs from *how* each step works.
- A common data format between steps (the packet) is what makes the functions reusable in different chains.
- Checking inputs at each step, and stopping with the name of the failed step, makes debugging much faster than one long script.

See `reflection.md` for the individual reflection.
