"""Create small CSV files with known problems, to test the chains on bad input."""
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
base = pd.read_csv(HERE / "ncr_air_quality.csv")
dw = base[base.station_id == "DW"].head(72).copy()          # 3 days of Dwarka

# 1. messy: text values, blanks, a negative, a short gap and a long gap
messy = dw.astype({"pm25_ugm3": object, "pm10_ugm3": object})
messy.iloc[5, messy.columns.get_loc("pm25_ugm3")] = "NA"
messy.iloc[6, messy.columns.get_loc("pm25_ugm3")] = ""
messy.iloc[20, messy.columns.get_loc("pm10_ugm3")] = "error"
messy.iloc[30, messy.columns.get_loc("pm25_ugm3")] = -15
for i in range(40, 50):                                     # 10 hours missing on day 2
    messy.iloc[i, messy.columns.get_loc("pm25_ugm3")] = None
messy.to_csv(HERE / "test_messy_DW.csv", index=False)

# 2. one day only, and only 12 hours of it
dw.head(12).to_csv(HERE / "test_too_short.csv", index=False)

# 3. sensor stuck for a whole day
stuck = dw.head(24).copy()
stuck["pm25_ugm3"] = 150.0
stuck.to_csv(HERE / "test_all_stuck.csv", index=False)

# 4. wrong column name
dw.rename(columns={"pm25_ugm3": "pm2_5"}).to_csv(HERE / "test_wrong_column.csv", index=False)
print("Test files written.")
