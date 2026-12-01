# -*- coding: utf-8 -*-
"""Himawari-8/9 AHI cloud mask and cloud-top height around Yushan and Lulin (NOAA L2 products, AWS open data).

Source  : s3://noaa-himawari8 (2019-12..2022) and s3://noaa-himawari9 (2023..), prefix AHI-L2-FLDK-Clouds/YYYY/MM/DD/HHMM/
          read anonymously over HTTPS. Only one 200x200 chunk per variable is fetched (HTTP range requests via h5py),
          not the 300-800 MB files.
Products: Enterprise cloud mask (CloudMask: 0 clear, 1 probably clear, 2 probably cloudy, 3 cloudy; CloudProbability)
          and ACHA cloud height (CldTopHght, metres).
Window  : pixels around each station on the 2 km full-disk grid (row, col computed from the JMA navigation and checked
          against the files' own Latitude/Longitude: centre pixel within ~1 km of the station).
Times   : LST 20, 21, 00, 04 (UTC 12, 13, 16, 20). Default years 2020-2024.
Output  : cache  %LOCALAPPDATA%/hehuan_cache/himawari/points.jsonl   (one line per timestep, resumable)
          table  data/processed/himawari/ahi_points.csv.gz
This is open data on AWS, not CODiS, so requests run in parallel (16 processes; h5py holds a global lock, so threads do not help).

usage: python scripts/fetch_himawari.py [start_date end_date] [--site hehuan]   (dates YYYY-MM-DD, end inclusive)
        --site yushan (default): Yushan and Lulin.  --site hehuan: Hehuanshan (C0H9C0) and Kunyang (C0H990),
        own cache points_hehuan.jsonl and table ahi_points_hehuan.csv.gz.
"""
import os
import sys
import json
import time
import pathlib
import datetime as dt
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import pandas as pd
import requests
import fsspec
import h5py

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "himawari"
CACHE.mkdir(parents=True, exist_ok=True)
OUT = ROOT / "data" / "processed" / "himawari"
OUT.mkdir(parents=True, exist_ok=True)

SITE = sys.argv[sys.argv.index("--site") + 1] if "--site" in sys.argv else "yushan"
SITES = {   # (row, col) 0-based on the 2 km full disk, and one read window covering every 7x7 window
    "yushan": ({"467550": (1520, 1785), "lulin": (1521, 1781)}, (1516, 1525, 1777, 1790), ""),
    "hehuan": ({"C0H9C0": (1488, 1805), "C0H990": (1489, 1805)}, (1484, 1493, 1801, 1809), "_hehuan"),
}
STATIONS, (R0, R1, C0, C1), TAG = SITES[SITE]
JSONL = CACHE / f"points{TAG}.jsonl"
UTC_HOURS = (12, 13, 16, 20)
FS = fsspec.filesystem("https")


def bucket(t):
    return "noaa-himawari8" if t < dt.datetime(2023, 1, 1) else "noaa-himawari9"


def list_files(t):
    pre = f"AHI-L2-FLDK-Clouds/{t:%Y/%m/%d/%H%M}/"
    b = bucket(t)
    r = requests.get(f"https://{b}.s3.amazonaws.com/", params={"list-type": "2", "prefix": pre}, timeout=60)
    r.raise_for_status()
    keys = [k.split("<")[0] for k in r.text.split("<Key>")[1:]]
    mask = next((k for k in keys if "CMSK" in k or "CLOUD_MASK" in k), None)
    hght = next((k for k in keys if "CHGT" in k or "CLOUD_HEIGHT" in k), None)
    return b, mask, hght


def read(b, key, names):
    with FS.open(f"https://{b}.s3.amazonaws.com/{key}", block_size=2**18, cache_type="blockcache") as f:
        h = h5py.File(f, "r")
        return {n: h[n][R0:R1, C0:C1].astype(float) for n in names if n in h}


def window(a, r, c, k):
    return a[r - R0 - k: r - R0 + k + 1, c - C0 - k: c - C0 + k + 1]


def one(t):
    for attempt in range(4):
        try:
            b, km, kh = list_files(t)
            rec = {"time_utc": t.strftime("%Y-%m-%d %H:%M"), "sat": b[-1]}
            if km is None:
                rec["missing"] = "mask"
                return rec
            m = read(b, km, ["CloudMask", "CloudProbability"])
            h = read(b, kh, ["CldTopHght"]) if kh else {}
            cm = m["CloudMask"]; cm[(cm < 0) | (cm > 3)] = np.nan
            cp = m["CloudProbability"]; cp[cp < 0] = np.nan
            ch = h.get("CldTopHght");
            if ch is not None:
                ch[ch < 0] = np.nan
            for s, (r, c) in STATIONS.items():
                for k, lab in ((0, "c"), (1, "3"), (2, "5"), (3, "7")):
                    w = window(cm, r, c, k)
                    rec[f"{s}_cloudy{lab}"] = round(float(np.nanmean(w >= 2)), 3) if np.isfinite(w).any() else None
                w5 = window(cm, r, c, 2)
                rec[f"{s}_prob5"] = round(float(np.nanmean(window(cp, r, c, 2))), 3) if np.isfinite(window(cp, r, c, 2)).any() else None
                if ch is not None:
                    hh = window(ch, r, c, 2)
                    cloudy = (w5 >= 2) & np.isfinite(hh)
                    n = np.isfinite(w5).sum()
                    rec[f"{s}_cth_med5"] = round(float(np.median(hh[cloudy])), 0) if cloudy.any() else None
                    for lab, lo, hi in (("high", 7000, 1e9), ("mid", 4000, 7000), ("low", -1, 4000)):
                        rec[f"{s}_frac_{lab}5"] = round(float((cloudy & (hh >= lo) & (hh < hi)).sum() / n), 3) if n else None
            return rec
        except Exception as e:  # network hiccups: retry with backoff
            err = repr(e)
            time.sleep(3 * (attempt + 1))
    return {"time_utc": t.strftime("%Y-%m-%d %H:%M"), "error": err[:200]}


def main(start="2020-01-01", end="2024-12-31"):
    done = set()
    if JSONL.exists():
        for line in JSONL.open(encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:   # a line cut off when a run was stopped
                continue
            if "error" not in r:
                done.add(r["time_utc"])
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    todo = [dt.datetime(d.year, d.month, d.day, hh) for d in (d0 + dt.timedelta(n) for n in range((d1 - d0).days + 1))
            for hh in UTC_HOURS]
    todo = [t for t in todo if t.strftime("%Y-%m-%d %H:%M") not in done]
    print(f"{len(done)} cached, {len(todo)} to fetch", flush=True)
    t0 = time.time(); n = 0
    with ProcessPoolExecutor(16) as ex, JSONL.open("a", encoding="utf-8") as fo:
        for fut in as_completed([ex.submit(one, t) for t in todo]):
            rec = fut.result()
            fo.write(json.dumps(rec, ensure_ascii=False) + "\n"); fo.flush()
            n += 1
            if n % 200 == 0:
                print(f"{n}/{len(todo)}  {time.time() - t0:.0f}s", flush=True)
    rows = []
    for l in JSONL.open(encoding="utf-8"):
        try:
            rows.append(json.loads(l))
        except json.JSONDecodeError:
            pass
    df = pd.DataFrame([r for r in rows if "error" not in r]).drop_duplicates("time_utc", keep="last")
    df["time_utc"] = pd.to_datetime(df["time_utc"])
    df["time_lst"] = df["time_utc"] + pd.Timedelta(hours=8)
    df.sort_values("time_utc").to_csv(OUT / f"ahi_points{TAG}.csv.gz", index=False)
    print("errors:", sum("error" in r for r in rows), "| rows:", len(df), "| missing mask:", int(df.get("missing", pd.Series()).notna().sum()))


if __name__ == "__main__":
    args = [a for i, a in enumerate(sys.argv[1:], 1) if a != "--site" and sys.argv[i - 1] != "--site"]
    main(*args[:2]) if len(args) >= 2 else main()
