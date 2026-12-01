# -*- coding: utf-8 -*-
"""Himawari-8/9 AHI infrared brightness temperature (L1b, HSD) around Yushan, Lulin, Hehuanshan and Kunyang.

Why: the second professor advised judging thin cirrus from brightness-temperature images ourselves rather than
relying on a ready-made cloud product (2026-12-01). This fetches the raw bands so scripts/ahi_bt_cloud.py can
apply its own tests.
Source : s3://noaa-himawari8 (to 2022-12-12) and s3://noaa-himawari9 (from 2022-12-13), prefix AHI-L1b-FLDK/,
         anonymous HTTPS. Only full-disk segment 3 (rows 1101-1650), which holds all four stations.
         About 2.6 MB per band per time step (about 38 GB for 2020-2024), decoded by scripts/ahi_hsd.py, and only a 42 x 33 pixel box is kept.
Bands  : B13 (10.4 um) and B15 (12.4 um), the split window used for thin cirrus.
Times  : LST 20, 21, 00, 04 (UTC 12, 13, 16, 20), default 2020-2024 (same as fetch_himawari.py).
Output : cache %LOCALAPPDATA%/hehuan_cache/himawari_bt/YYYYMM/YYYYMMDD_HHMM.npz (uint16, BT x 100, 0 = missing),
         resumable. Files that do not exist on AWS are logged in missing.txt.
Open data on AWS, not CODiS, so requests run in parallel (12 threads; bz2 releases the GIL).

usage: python scripts/fetch_himawari_bt.py [start_date end_date]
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
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "himawari_bt"
CACHE.mkdir(parents=True, exist_ok=True)
ROWS, COLS = (1484, 1526), (1777, 1810)       # absolute 0-based, stop exclusive
BANDS = ("B13", "B15")       # B07 (3.9 um) left out: 50 % more download, and low cloud is the ground rule's job
UTC_HOURS = (12, 13, 16, 20)
H9_FROM = dt.datetime(2022, 12, 13)
S = requests.Session()


def path(t):
    return CACHE / f"{t:%Y%m}" / f"{t:%Y%m%d_%H%M}.npz"


def url(t, band, sat):
    return (f"https://noaa-himawari{sat}.s3.amazonaws.com/AHI-L1b-FLDK/{t:%Y/%m/%d/%H%M}/"
            f"HS_H0{sat}_{t:%Y%m%d_%H%M}_{band}_FLDK_R20_S0310.DAT.bz2")


def one(t):
    sats = (9, 8) if t >= H9_FROM else (8, 9)
    out = {}
    for band in BANDS:
        for attempt in range(4):
            try:
                for sat in sats:
                    r = S.get(url(t, band, sat), timeout=120)
                    if r.status_code == 200:
                        break
                if r.status_code != 200:
                    return t, f"missing {band}"
                d = ahi_hsd.read_bt(r.content, ROWS, COLS)
                out[band] = np.where(np.isfinite(d["bt"]), np.round(d["bt"] * 100), 0).astype(np.uint16)
                out["sat"] = np.array(sat)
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


def main(start="2020-01-01", end="2024-12-31"):
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    miss_file = CACHE / "missing.txt"
    known_missing = set(miss_file.read_text(encoding="utf-8").split("\n")) if miss_file.exists() else set()
    todo = [dt.datetime(d.year, d.month, d.day, hh) for d in (d0 + dt.timedelta(n) for n in range((d1 - d0).days + 1))
            for hh in UTC_HOURS]
    todo = [t for t in todo if not path(t).exists() and f"{t:%Y%m%d_%H%M}" not in known_missing]
    # validation set first (2020-2021 evenings, the years with Yushan manual cloud), then everything else
    todo.sort(key=lambda t: (not (t.year <= 2021 and t.hour in (12, 13)), t))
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
