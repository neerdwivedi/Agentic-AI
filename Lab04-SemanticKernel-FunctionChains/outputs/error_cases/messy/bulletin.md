# Air quality bulletin: Dwarka Sector 8 (DW)

**Latest day (2026-11-03): AQI 311, Very Poor** (dominant pollutant PM2.5)

Health advice: Avoid outdoor exercise; sensitive groups should stay indoors; keep windows closed at night and early morning.

| Date | PM2.5 | PM10 | Sub-index PM2.5 | Sub-index PM10 | AQI | Category |
|---|---|---|---|---|---|---|
| 2026-11-01 | 136.9 | 222.8 | 313 | 182 | 313 | Very Poor |
| 2026-11-02 | 161.6 | 239.7 | 332 | 193 | 332 | Very Poor |
| 2026-11-03 | 133.8 | 222.3 | 311 | 182 | 311 | Very Poor |

Period mean AQI 319 (Very Poor). Worst day 2026-11-02 (AQI 332). Days by category: Very Poor 3.
Data quality: missing 12, negative 1, not a number 1 values removed before averaging.

Processing log:
1. load_station: 72 hourly readings, 2026-11-01 00:00 to 2026-11-03 23:00
2. screen_readings: 14 values blanked (missing 12, negative 1, not a number 1)
3. fill_short_gaps: 4 values filled (gaps of 2 h or less)
4. daily_averages: 3 days, 3 with at least 16 valid hours
5. daily_aqi: mean AQI 319, worst 332 on 2026-11-02
6. write_bulletin: bulletin written