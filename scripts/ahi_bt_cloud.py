# -*- coding: utf-8 -*-
"""Our own night-time cloud tests from Himawari brightness temperature (BT), as the second professor advised
("judge it from the brightness-temperature images yourself" rather than a ready-made cloud product, 2026-12-01).

Input : cache %LOCALAPPDATA%/hehuan_cache/himawari_bt/ (scripts/fetch_himawari_bt.py; B13 10.4 um, B15 12.4 um,
        LST 20, 21, 00, 04, 2020-2024). Not published (large); this script writes only per-station summaries.
Tests (per 2 km pixel; all thresholds fixed here BEFORE comparing with any truth, the grid in SENS is reported as a
sensitivity check, never used to pick the main one):
  1. Cold test (opaque cloud): a pixel is cloudy when BT13 is more than 6 K below its clear-sky reference.
     Clear-sky reference = 90th percentile of BT13 at that pixel and hour over a 31-day moving window (at least
     15 values). Clouds are colder than the ground at night, so the warm end of a month of nights is mostly clear sky.
  2. Split-window test (thin cirrus): ice cloud absorbs more at 12.4 um than at 10.4 um, so BT13 - BT15 rises above
     the clear-sky value over semi-transparent cirrus (Inoue, 1985). A pixel is "thin cirrus" when BT13 - BT15 is more
     than 1.5 K above its clear-sky reference = median of BT13 - BT15 over the same 31-day window, using only times
     when that pixel is within 2 K of its BT13 reference (warm, so most likely clear).
  Cloudy = test 1 or test 2. Station clear = cloudy share in the 5x5 window <= 0.2 (same window and cut as the
  cloud product in scripts/himawari_check.py). thin5 = share of the 5x5 window flagged only by test 2 (cirrus the cold test misses).
Output: data/processed/himawari/ahi_bt_points.csv.gz (one row per time step, per-station window statistics),
        and the same for the sensitivity grid (cold 3/6/9 K x split 1.0/1.5/2.5 K).
"""
import os
import sys
import glob
import pathlib

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "himawari_bt"
OUT = ROOT / "data" / "processed" / "himawari"
R0, C0 = 1484, 1777                                  # box origin (absolute 0-based), see fetch_himawari_bt.py
STATIONS = {"467550": (1520, 1785), "lulin": (1521, 1781), "C0H9C0": (1488, 1805), "C0H990": (1489, 1805)}
COLD, SPLIT, WARM, CUT = 6.0, 1.5, 2.0, 0.2
SENS = [(c, s) for c in (3.0, 6.0, 9.0) for s in (1.0, 1.5, 2.5)]


def load():
    files = sorted(glob.glob(str(CACHE / "*" / "*.npz")))
    times, b13, b15 = [], [], []
    for f in files:
        z = np.load(f)
        times.append(pd.to_datetime(pathlib.Path(f).stem, format="%Y%m%d_%H%M"))
        b13.append(z["B13"]); b15.append(z["B15"])
    b13 = np.array(b13, dtype=np.float32) / 100; b15 = np.array(b15, dtype=np.float32) / 100
    b13[b13 == 0] = np.nan; b15[b15 == 0] = np.nan
    return pd.DatetimeIndex(times), b13, b15


def rolling_refs(times, b13, b15):
    """Per pixel and UTC hour: 31-day 90th percentile of BT13, and the warm-time median of BT13 - BT15."""
    n, ny, nx = b13.shape
    tref = np.full_like(b13, np.nan); dref = np.full_like(b13, np.nan)
    for hh in sorted(set(times.hour)):
        idx = np.where(times.hour == hh)[0]
        days = times[idx].normalize()
        full = pd.date_range(days.min(), days.max(), freq="D")
        a = pd.DataFrame(b13[idx].reshape(len(idx), -1), index=days).reindex(full)
        t = a.rolling(31, center=True, min_periods=15).quantile(0.9)
        d = pd.DataFrame((b13[idx] - b15[idx]).reshape(len(idx), -1), index=days).reindex(full)
        warm = a >= t - WARM
        dr = d.where(warm).rolling(31, center=True, min_periods=5).median()
        tref[idx] = t.reindex(days).to_numpy().reshape(len(idx), ny, nx)
        dref[idx] = dr.reindex(days).to_numpy().reshape(len(idx), ny, nx)
    return tref, dref


def window(a, r, c, k=2):
    return a[:, r - R0 - k: r - R0 + k + 1, c - C0 - k: c - C0 + k + 1]


def summarise(times, b13, b15, tref, dref, cold, split, tag=""):
    cold_f = (tref - b13) > cold
    thin_f = ((b13 - b15) - dref) > split
    ok = np.isfinite(b13) & np.isfinite(b15) & np.isfinite(tref) & np.isfinite(dref)
    cols = {}
    for s, (r, c) in STATIONS.items():
        w_ok = window(ok, r, c)
        nok = w_ok.sum(axis=(1, 2)).astype(float)
        nok[nok < 13] = np.nan                       # need at least half of the 25 pixels
        cloudy = (window(cold_f, r, c) | window(thin_f, r, c)) & w_ok
        thin_only = window(thin_f, r, c) & ~window(cold_f, r, c) & w_ok
        cols[f"{s}_cloudy5{tag}"] = cloudy.sum(axis=(1, 2)) / nok
        if not tag:
            cols[f"{s}_thin5"] = thin_only.sum(axis=(1, 2)) / nok
            cols[f"{s}_cold5"] = (window(cold_f, r, c) & w_ok).sum(axis=(1, 2)) / nok
            cols[f"{s}_bt13"] = b13[:, r - R0, c - C0]
            cols[f"{s}_dT"] = (tref - b13)[:, r - R0, c - C0]
            cols[f"{s}_btd"] = (b13 - b15)[:, r - R0, c - C0]
            cols[f"{s}_btd_anom"] = ((b13 - b15) - dref)[:, r - R0, c - C0]
    return pd.DataFrame(cols, index=times)


def main():
    times, b13, b15 = load()
    print(f"{len(times)} time steps ({times.min():%Y-%m-%d} .. {times.max():%Y-%m-%d})")
    tref, dref = rolling_refs(times, b13, b15)
    out = summarise(times, b13, b15, tref, dref, COLD, SPLIT)
    for c, s in SENS:
        out = out.join(summarise(times, b13, b15, tref, dref, c, s, tag=f"_c{c:g}_s{s:g}"))
    out.index.name = "time_utc"
    out = out.reset_index()
    out.insert(1, "time_lst", out["time_utc"] + pd.Timedelta(hours=8))
    out.round(3).to_csv(OUT / "ahi_bt_points.csv.gz", index=False)
    s = "467550"
    print(out[[f"{s}_cloudy5", f"{s}_thin5", f"{s}_cold5", f"{s}_btd"]].describe().round(2).to_string())


if __name__ == "__main__":
    main()
