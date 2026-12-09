# -*- coding: utf-8 -*-
"""Radiosonde profiles of Taipei (58968) and Hualien (59362) from NOAA IGRA v2.2 (public). One zip per station, cached outside the repo.
Keeps 2008 onwards, pressure levels 1000-200 hPa with temperature and humidity.
Output: data/processed/igra/<id>_profiles.csv.gz  (time in LST = UTC+8, p hPa, z m, t degC, rh %, dpd degC)
"""
import io
import pathlib
import sys
import zipfile

import pandas as pd
import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from hehuan import config as C   # noqa: E402

URL = "https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/access/data-por/{}-data.txt.zip"
STATIONS = {"taipei": "TWM00058968", "hualien": "TWM00059362"}


def num(s, scale=1.0):
    v = int(s)
    return None if v <= -8888 else v / scale


def parse(raw):
    z = zipfile.ZipFile(io.BytesIO(raw)); rows = []; t = None
    with z.open(z.namelist()[0]) as f:
        for b in f:
            l = b.decode("ascii", "replace")
            if l[0] == "#":
                y, hour = int(l[13:17]), int(l[24:26])
                t = None if y < 2008 or hour > 23 else pd.Timestamp(y, int(l[18:20]), int(l[21:23]), hour) + pd.Timedelta(hours=8)
            elif t is not None:
                p = num(l[9:15], 100.0)
                if p is None or not 200 <= p <= 1030:
                    continue
                rows.append((t, p, num(l[16:21]), num(l[22:27], 10.0), num(l[28:33], 10.0), num(l[34:39], 10.0)))
    return pd.DataFrame(rows, columns=["time", "p", "z", "t", "rh", "dpd"])


def main():
    cache = C.CACHE_DIR / "igra"; cache.mkdir(parents=True, exist_ok=True)
    out = C.PROCESSED / "igra"; out.mkdir(exist_ok=True)
    for name, sid in STATIONS.items():
        f = cache / f"{sid}.zip"
        if not f.exists():
            r = requests.get(URL.format(sid), timeout=300); r.raise_for_status(); f.write_bytes(r.content)
        d = parse(f.read_bytes()); d = d[d.t.notna()]
        d.to_csv(out / f"{name}_profiles.csv.gz", index=False, compression="gzip")
        g = d.groupby("time").agg(n=("p", "size"), rh=("rh", "count"), dpd=("dpd", "count"), n_mid=("p", lambda x: ((x >= 400) & (x <= 850)).sum()))
        g["h"] = g.index.hour; g["y"] = g.index.year
        print(name, len(d)); print(g[g.h.isin([8, 20])].groupby(["y", "h"]).agg(soundings=("n", "size"), rh=("rh", "mean"), dpd=("dpd", "mean"), n_mid=("n_mid", "mean")).round(1).unstack().to_string())
        print(d[d.time == d[d.time.dt.hour == 20].time.iloc[-1]].to_string())


if __name__ == "__main__":
    main()
