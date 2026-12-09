"""IngestPlugin: reads hourly readings for one station from a CSV file."""
from pathlib import Path
from typing import Annotated

import pandas as pd
from semantic_kernel.functions import kernel_function

from .envelope import ChainInputError, pack

REQUIRED = ["timestamp", "station_id", "station_name", "pm25_ugm3", "pm10_ugm3"]


class IngestPlugin:

    @kernel_function(name="load_station",
                     description="Load the hourly PM2.5 and PM10 readings of one station from a CSV file.")
    def load_station(self,
                     file_path: Annotated[str, "path to the CSV file"],
                     station_id: Annotated[str, "station id, e.g. GGN"]) -> Annotated[str, "readings packet (JSON)"]:
        path = Path(file_path)
        if not path.exists():
            raise ChainInputError(f"load_station: file '{file_path}' not found.")
        df = pd.read_csv(path, dtype=str)
        missing = [c for c in REQUIRED if c not in df.columns]
        if missing:
            raise ChainInputError(f"load_station: column(s) missing: {', '.join(missing)}.")
        sid = str(station_id).strip().upper()
        rows = df[df["station_id"].str.upper() == sid]
        if rows.empty:
            known = ", ".join(sorted(df["station_id"].str.upper().unique()))
            raise ChainInputError(f"load_station: no readings for station '{station_id}'. Stations in file: {known}.")
        rows = rows.sort_values("timestamp")
        # keep the raw text; screening decides what is a valid number
        readings = [{"timestamp": r.timestamp, "pm25": r.pm25_ugm3, "pm10": r.pm10_ugm3}
                    for r in rows.itertuples()]
        station = {"id": sid, "name": rows["station_name"].iloc[0]}
        log = [f"load_station: {len(readings)} hourly readings, {readings[0]['timestamp']} to "
               f"{readings[-1]['timestamp']}"]
        return pack("readings", station, log, readings=readings)
