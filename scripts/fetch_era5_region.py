# -*- coding: utf-8 -*-
"""ERA5 (via Open-Meteo, models=era5) on a coarse grid around Taiwan, for the synoptic-scale check.

Why   : a third professor (interview 2026-12-04) said that more than 80 % of mountain cloud is set by the
        synoptic weather and that ERA5 should be read over a large area (all of Taiwan or wider), not at the
        mountain grid cell. scripts/synoptic_check.py tests how much the large-area fields explain at Yushan.
Grid  : 13 points: 3 x 3 over Taiwan (22.0, 23.75, 25.5 N x 119.5, 121.0, 122.5 E) and 4 outer points
        (20 N and 27.5 N at 121 E; 23.75 N at 117 E and 125 E).
Period: 2008-2021 (the years with Yushan manual night cloud). One request per point, 75 s apart
        (rate limit counts weight, see fetch_era5_openmeteo.py).
Output: %LOCALAPPDATA%/hehuan_cache/era5_region/p_<lat>_<lon>.csv.gz, then one wide table restricted to
        LST 20 and 21: data/processed/era5/era5_region_evening.csv.gz
"""
import os
import sys
import time
import pathlib

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from fetch_era5_openmeteo import API  # noqa: E402
import requests  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "era5_region"
CACHE.mkdir(parents=True, exist_ok=True)
POINTS = [(la, lo) for la in (22.0, 23.75, 25.5) for lo in (119.5, 121.0, 122.5)] + \
         [(20.0, 121.0), (27.5, 121.0), (23.75, 117.0), (23.75, 125.0)]
HOURLY = ["cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "pressure_msl",
          "relative_humidity_2m", "wind_speed_10m", "wind_direction_10m", "precipitation"]
SHORT = dict(zip(HOURLY, ["tcc", "lcc", "mcc", "hcc", "msl", "rh", "ws", "wd", "pr"]))


def fetch(lat, lon):
    p = dict(latitude=lat, longitude=lon, start_date="2008-01-01", end_date="2021-12-31",
             hourly=",".join(HOURLY), timezone="Asia/Taipei", models="era5")
    for attempt in range(6):
        r = requests.get(API, params=p, timeout=300)
        if r.status_code == 429:
            print("  429, sleeping 90 s", flush=True); time.sleep(90); continue
        r.raise_for_status()
        return pd.DataFrame(r.json()["hourly"])
    raise RuntimeError("gave up after repeated 429")


if __name__ == "__main__":
    wide = []
    for i, (la, lo) in enumerate(POINTS):
        f = CACHE / f"p_{la}_{lo}.csv.gz"
        if not f.exists():
            df = fetch(la, lo); df.to_csv(f, index=False); print("got", la, lo, len(df), flush=True)
            time.sleep(75)
        df = pd.read_csv(f, parse_dates=["time"]).set_index("time")
        df = df[df.index.hour.isin([20, 21])].rename(columns=SHORT)
        wide.append(df.add_prefix(f"p{i}_"))
    out = ROOT / "data" / "processed" / "era5"
    out.mkdir(parents=True, exist_ok=True)
    w = pd.concat(wide, axis=1)
    w.round(2).to_csv(out / "era5_region_evening.csv.gz")
    print("wide table", w.shape)
