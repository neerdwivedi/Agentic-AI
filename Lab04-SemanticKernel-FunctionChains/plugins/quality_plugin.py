"""QualityPlugin: decides which readings can be trusted, and fills short gaps."""
from typing import Annotated

import pandas as pd
from semantic_kernel.functions import kernel_function

from .envelope import pack, unpack

POLLUTANTS = ("pm25", "pm10")


def _to_number(text):
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(value) else value


def _stuck_mask(series, hours):
    """True for every reading in a run of `hours` or more identical values."""
    run_id = (series != series.shift()).cumsum()
    run_len = series.groupby(run_id).transform("size")
    return series.notna() & (run_len >= hours)


def _spike_mask(series, window=7, n_sd=6.0):
    """Hampel-style rule: far from the rolling median in robust SDs AND more than
    double (or under half) that median, so normal day-night swings are not flagged."""
    med = series.rolling(window, center=True, min_periods=3).median()
    mad = (series - med).abs().rolling(window, center=True, min_periods=3).median()
    robust_sd = (1.4826 * mad).clip(lower=(0.05 * med).clip(lower=1.0))
    far = (series - med).abs() > n_sd * robust_sd
    jump = (series > 2 * med) | (series < 0.5 * med)
    return far & jump


class QualityPlugin:

    @kernel_function(name="screen_readings",
                     description="Flag non-numeric, negative, out-of-range, stuck and spike readings and blank them out.")
    def screen_readings(self,
                        data: Annotated[str, "readings packet from load_station"],
                        valid_max: Annotated[float, "highest believable value, ug/m3"] = 999.0,
                        stuck_hours: Annotated[int, "identical values in a row that mean a stuck sensor"] = 6
                        ) -> Annotated[str, "screened packet (JSON)"]:
        packet = unpack(data, ["readings"], "screen_readings")
        df = pd.DataFrame(packet["readings"])
        flags = []
        for p in POLLUTANTS:
            raw = df[p]
            values = raw.map(_to_number)
            reasons = pd.Series([None] * len(df), dtype=object)
            reasons[values.isna() & raw.notna() & (raw.astype(str).str.strip() != "")] = "not a number"
            reasons[values.isna() & reasons.isna()] = "missing"
            reasons[(values < 0) & reasons.isna()] = "negative"
            reasons[(values > float(valid_max)) & reasons.isna()] = "out of range"
            ok = values.where(reasons.isna())
            reasons[_stuck_mask(ok, int(stuck_hours)) & reasons.isna()] = "stuck sensor"
            ok = values.where(reasons.isna())
            reasons[_spike_mask(ok) & reasons.isna()] = "spike"
            for i in reasons[reasons.notna()].index:
                flags.append({"timestamp": df.at[i, "timestamp"], "pollutant": p,
                              "value": raw[i], "reason": reasons[i]})
            df[p] = values.where(reasons.isna())

        counts = {}
        for f in flags:
            counts[f["reason"]] = counts.get(f["reason"], 0) + 1
        log = packet["log"] + [f"screen_readings: {len(flags)} values blanked "
                               f"({', '.join(f'{k} {v}' for k, v in counts.items()) or 'none'})"]
        readings = df.astype(object).where(df.notna(), None).to_dict(orient="records")
        return pack("screened", packet["station"], log, readings=readings, flags=flags, flag_counts=counts)

    @kernel_function(name="fill_short_gaps",
                     description="Fill gaps of up to max_gap hours by straight-line interpolation; longer gaps stay empty.")
    def fill_short_gaps(self,
                        data: Annotated[str, "screened packet"],
                        max_gap: Annotated[int, "longest gap to fill, in hours"] = 2) -> Annotated[str, "filled packet"]:
        packet = unpack(data, ["screened"], "fill_short_gaps")
        df = pd.DataFrame(packet["readings"])
        filled_total = 0
        for p in POLLUTANTS:
            s = pd.to_numeric(df[p], errors="coerce")
            gap_id = s.notna().cumsum()
            gap_len = s.isna().groupby(gap_id).transform("sum")
            inside = s.ffill().notna() & s.bfill().notna()          # not at the start or end
            fillable = s.isna() & (gap_len <= int(max_gap)) & inside
            interpolated = s.interpolate(limit_area="inside")
            filled_total += int(fillable.sum())
            df[p] = s.where(~fillable, interpolated.round(1))
        log = packet["log"] + [f"fill_short_gaps: {filled_total} values filled (gaps of {max_gap} h or less)"]
        readings = df.astype(object).where(df.notna(), None).to_dict(orient="records")
        return pack("filled", packet["station"], log, readings=readings,
                    flags=packet["flags"], flag_counts=packet["flag_counts"])
