# Learning Reflection

**Neer Dwivedi | Reg. No. 24215217 | Lab 3: FastAPI Service with Custom Actions**

## 1. Why did you select this particular application?

Air pollution is the one data problem everyone in Delhi NCR lives with. Every November the AQI apps turn purple, but the numbers on them are rarely explained, and I wanted to understand how the index is actually calculated instead of just reading it. It is also a good data science problem: the AQI is a precise calculation with an official table, sensor data is messy in realistic ways, and "is it getting worse?" is a genuine statistical question.

## 2. How does your API address a data science problem?

It turns a raw hourly stream into three decisions. The AQI action converts concentrations into the official health scale. The sensor check decides which readings can be trusted, using robust statistics (median and MAD) so that the faulty values cannot distort the check itself. The trend test uses the Mann-Kendall test to decide whether a change over two weeks is real or just weather. The station report chains all three, so cleaning happens before averaging and averaging before trend testing, in the right order.

## 3. What custom actions did you implement?

1. **AQI calculation** (`POST /actions/aqi`): sub-indices by linear interpolation in the CPCB bands, AQI as the maximum, category, dominant pollutant and health advice.
2. **Sensor data quality check** (`POST /actions/sensor-check`): missing, negative, out-of-range, stuck-sensor and spike (Hampel filter) detection, with the mean before and after cleaning.
3. **Trend test** (`POST /actions/trend`): least-squares slope and the Mann-Kendall test with a p-value.
4. **Station report** (`GET /stations/{station_id}/report`): all three combined, with recommended actions.

## 4. What is the significance of the OpenAPI specification?

It is a machine-readable description of the whole API: every path, parameter, request body, response and error. FastAPI builds it automatically from the type hints and Pydantic models, so it cannot go out of date. Swagger UI and ReDoc are generated from it, which let me test every endpoint in the browser without writing a client. For agentic AI it matters even more: an LLM agent can read an OpenAPI specification and call the endpoints as tools, so the same file that documents the API for people also describes it to an agent.

## 5. What challenges did you encounter, and how did you resolve them?

- **False spikes.** My first spike rule (4 robust standard deviations from the local median) flagged 4 to 7 normal readings at every station, because pollution genuinely swings between night and afternoon. I raised the threshold to 6 and added a second condition: the reading must also be more than double or less than half the local median. After that, only the real 985 spike in Gurugram was flagged.
- **A step change is not a trend.** In my first dataset Dwarka improved suddenly on one day, and Mann-Kendall did not call it significant, because a test for steady change is weak on a single jump. That taught me what the test actually measures. I changed the simulation to a gradual improvement, which is what I meant to model, and noted step changes as a limitation.
- **Incomplete days.** After the stuck readings were removed, 6 November in Gurugram had only 14 hours. Averaging it anyway would have produced a daily AQI from incomplete data. I applied the CPCB rule of at least 16 hours and the report now skips that day and says so.
- **Long validation errors.** FastAPI's default 422 response was hard to read, so I added a handler that returns only the field and the problem.

## 6. What improvements would you make in the future?

- Load real hourly data from CPCB stations and compare the results with the official AQI bulletins.
- Add the other AQI pollutants (NO2, SO2, CO, O3, NH3, Pb).
- Use a modified Mann-Kendall test that corrects for autocorrelation between consecutive days.
- Add a forecasting action (for example, next-day AQI from the last week and the weather), and store data in a database instead of a CSV.
