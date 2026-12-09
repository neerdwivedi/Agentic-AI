# Air quality bulletin: Sector 51 (GGN)

**Latest day (2026-11-14): AQI 259, Poor** (dominant pollutant PM2.5)

Health advice: Everyone should reduce prolonged outdoor exertion; sensitive groups should avoid it.

| Date | PM2.5 | PM10 | Sub-index PM2.5 | Sub-index PM10 | AQI | Category |
|---|---|---|---|---|---|---|
| 2026-11-01 | 118.4 | 208.2 | 295 | 172 | 295 | Poor |
| 2026-11-02 | 109.2 | 194.8 | 264 | 163 | 264 | Poor |
| 2026-11-03 | 119.2 | 210.1 | 297 | 173 | 297 | Poor |
| 2026-11-04 | 121.9 | 217.4 | 301 | 178 | 301 | Very Poor |
| 2026-11-05 | 97.7 | 177.9 | 226 | 152 | 226 | Poor |
| 2026-11-06 | 114.3 | 233.1 | - | - | - | Not reported (14 valid hours) |
| 2026-11-07 | 108.8 | 193.2 | 263 | 162 | 263 | Poor |
| 2026-11-08 | 115.7 | 208.1 | 286 | 172 | 286 | Poor |
| 2026-11-09 | 117.0 | 215.3 | 290 | 177 | 290 | Poor |
| 2026-11-10 | 119.6 | 215.6 | 299 | 177 | 299 | Poor |
| 2026-11-11 | 101.3 | 179.1 | 238 | 153 | 238 | Poor |
| 2026-11-12 | 114.7 | 205.2 | 282 | 170 | 282 | Poor |
| 2026-11-13 | 100.0 | 179.2 | 233 | 153 | 233 | Poor |
| 2026-11-14 | 107.6 | 194.7 | 259 | 163 | 259 | Poor |

Period mean AQI 272 (Poor). Worst day 2026-11-04 (AQI 301). Days by category: Poor 12, Very Poor 1.
Data quality: stuck sensor 10, negative 1, spike 1 values removed before averaging.
Not reported (under 16 valid hours): 2026-11-06.

Processing log:
1. load_station: 336 hourly readings, 2026-11-01 00:00 to 2026-11-14 23:00
2. screen_readings: 12 values blanked (stuck sensor 10, negative 1, spike 1)
3. fill_short_gaps: 2 values filled (gaps of 2 h or less)
4. daily_averages: 14 days, 13 with at least 16 valid hours
5. daily_aqi: mean AQI 272, worst 301 on 2026-11-04
6. write_bulletin: bulletin written