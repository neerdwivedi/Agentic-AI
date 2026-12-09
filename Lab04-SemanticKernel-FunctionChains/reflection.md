# Learning Reflection

**Neer Dwivedi | Reg. No. 24215217 | Lab 4: Semantic Kernel Service Wrapper with Function Chains**

## Why did you select this particular application?

I continued with air quality in Delhi NCR from my earlier labs because a daily AQI bulletin is a real workflow with a fixed order of steps, and the order matters: if the readings from a stuck sensor are averaged before they are removed, the AQI for that day is wrong. That made it a natural fit for a function chain, where each step is a separate, testable function and the chain guarantees the order.

## What is the role of Semantic Kernel in your application?

Semantic Kernel is the layer that holds and runs the functions. Each method is decorated with `@kernel_function`, which gives it a name, a description and typed, described parameters. The kernel registers the methods as plugins (`ingest`, `quality`, `aqi`, `bulletin`) and runs them through `kernel.invoke()` with `KernelArguments`. Because every function is described in the same way, an AI planner could later choose and call them too, and a semantic (LLM) function could be added to a chain without changing the others.

## What functions did you develop, and how are they connected?

Nine functions: `load_station`, `screen_readings`, `fill_short_gaps`, `daily_averages`, `daily_aqi`, `hourly_profile`, `write_bulletin`, `peak_hours_advice` and `rank_stations`. They are connected through a common JSON "packet": each function returns a packet with a `kind` (readings, screened, filled, daily, aqi, ...), and the next function takes that packet as its `data` input. The main chain is load → screen → fill gaps → daily averages → daily AQI → bulletin. The same first steps are reused in the peak-hours chain and in the network ranking.

## How does the service wrapper manage function execution?

`AirWatchPipeline` creates the kernel, registers the plugins and reads the chains from `pipelines.json`. For a chain it fills in the parameters (file and station), calls each function in order, passes the previous output in as `data`, times the step, prints a one-line summary and saves the packet to `outputs/`. If a step raises an error it stops, and the result says which step failed and why. It can also run a single function, and `run_network()` runs a chain for several stations and combines the results.

## How does function chaining improve data processing and automation?

The workflow becomes one call instead of six, and it always runs in the right order. Each intermediate result is saved, so I can see exactly where a number came from (for example, why 6 November in Gurugram was not reported). The functions are small and reusable: `screen_readings` is used by all three chains. My manual-versus-chain test gave identical results, so the automation adds reliability without changing the answer.

## What challenges did you encounter, and how did you resolve them?

- **Errors were hidden.** Semantic Kernel wraps the exception from a plugin inside its own exception, so the message at the top was generic. I made the wrapper follow the exception's `__cause__` back to my own message, such as "column(s) missing: pm25_ugm3".
- **Functions called in the wrong order failed with confusing pandas errors.** I added the `kind` field to every packet and a check at the start of each function, so the message now says what it expected and what it got.
- **"NA" and blanks.** pandas turns "NA" into a missing value when reading a CSV, but a text value like "error" stays text. I load everything as text and let `screen_readings` decide, so both cases are caught and counted separately.
- **Normal variation looked like spikes.** Pollution can double between afternoon and night, so a simple distance-from-median rule flagged normal hours. A reading now has to be both far from the local median (in robust standard deviations) and more than double or less than half of it.

## How would you extend your application to solve a more complex data science problem?

I would add a forecasting step (next-day AQI from the last seven days and weather data), a semantic function that writes the bulletin in Hindi for wider reach, and conditional chains that stop and raise an alert when too much data is faulty. Serving the chains through the FastAPI service from Lab 3 would let other apps request a bulletin for any station.
