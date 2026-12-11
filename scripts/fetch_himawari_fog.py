# -*- coding: utf-8 -*-
"""Himawari-8 B07 (3.9 um) and B13 (10.4 um) brightness temperature around Alishan and Yushan, 20 and 21 LST,
2020-2021 (the only years with both the satellite and night-time manual observations). For docs/DECISIONS.md D25.
Same source and decoder as fetch_himawari_bt.py (AHI-L1b-FLDK segment 3 on AWS open data, anonymous HTTPS).
Output: cache %LOCALAPPDATA%/hehuan_cache/himawari_fog/YYYYMM/YYYYMMDD_HHMM.npz (uint16, BT x 100, 0 = missing), resumable.
usage: python scripts/fetch_himawari_fog.py [start_date end_date]
"""
import os
import sys
import time
import pathlib
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ahi_hsd  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "himawari_fog"
CACHE.mkdir(parents=True, exist_ok=True)
ROWS, COLS = (1514, 1526), (1773, 1792)       # absolute 0-based, stop exclusive: Alishan (1519, 1779), Yushan (1520, 1785)
BANDS = ("B07", "B13")
UTC_HOURS = (12, 13)
S = requests.Session()


def path(t):
    return CACHE / f"{t:%Y%m}" / f"{t:%Y%m%d_%H%M}.npz"


def url(t, band):
    return (f"https://noaa-himawari8.s3.amazonaws.com/AHI-L1b-FLDK/{t:%Y/%m/%d/%H%M}/"
            f"HS_H08_{t:%Y%m%d_%H%M}_{band}_FLDK_R20_S0310.DAT.bz2")


def one(t):
    out = {}
    for band in BANDS:
        for attempt in range(4):
            try:
                r = S.get(url(t, band), timeout=120)
                if r.status_code != 200:
                    return t, f"missing {band}"
                d = ahi_hsd.read_bt(r.content, ROWS, COLS)
                out[band] = np.where(np.isfinite(d["bt"]), np.round(d["bt"] * 100), 0).astype(np.uint16)
                break
            except Exception as e:  # network hiccups: retry with backoff
                err = repr(e)[:150]
                time.sleep(3 * (attempt + 1))
        else:
            return t, f"error {band} {err}"
    p = path(t)
    p.parent.mkdir(exist_ok=True)
    np.savez_compressed(p, **out)
    return t, "ok"


def main(start="2020-01-01", end="2021-12-31"):
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    miss_file = CACHE / "missing.txt"
    known = set(miss_file.read_text(encoding="utf-8").split("\n")) if miss_file.exists() else set()
    todo = [dt.datetime(d.year, d.month, d.day, hh) for d in (d0 + dt.timedelta(n) for n in range((d1 - d0).days + 1))
            for hh in UTC_HOURS]
    todo = [t for t in todo if not path(t).exists() and f"{t:%Y%m%d_%H%M}" not in known]
    print(f"{len(todo)} to fetch", flush=True)
    t0 = time.time(); n = 0; bad = []
    with ThreadPoolExecutor(12) as ex, miss_file.open("a", encoding="utf-8") as fm:
        for fut in as_completed([ex.submit(one, t) for t in todo]):
            t, status = fut.result()
            n += 1
            if status.startswith("missing"):
                fm.write(f"{t:%Y%m%d_%H%M}\n"); fm.flush()
            elif status != "ok":
                bad.append((t, status))
            if n % 200 == 0:
                print(f"{n}/{len(todo)}  {time.time() - t0:.0f}s  errors {len(bad)}", flush=True)
    print("done", n, "| errors (will retry next run):", len(bad), bad[:5])


if __name__ == "__main__":
    main(*sys.argv[1:3]) if len(sys.argv) >= 3 else main()
