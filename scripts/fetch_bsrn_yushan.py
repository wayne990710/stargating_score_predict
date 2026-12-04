# -*- coding: utf-8 -*-
"""Yushan BSRN station (no. 84, YUS, 3,858 m): 1-minute long-wave downward radiation from PANGAEA.

Why   : a third professor (interview 2026-12-04) advised comparing the Yushan long-wave radiation with the manual
        night cloud: with cloud the pyrgeometer sees the warm cloud base, without cloud the cold sky.
Source: PANGAEA monthly datasets "Basic measurements of radiation at station Yushan (YYYY-MM)" (Lin, K.-W.,
        Central Weather Administration), open access under the BSRN License 1.0, 2018-04 onwards with gaps.
        One request per month, sequential, 3 s apart.
Output: cache  %LOCALAPPDATA%/hehuan_cache/bsrn_yus/YYYY-MM.txt   (raw PANGAEA text, not in the repo)
        table  %LOCALAPPDATA%/hehuan_cache/bsrn_yus/yus_hourly.csv.gz (not in the repo, see below)
Hourly table: time = LST hour label H (LST = UTC + 8). The CWA hourly values and the manual cloud at H describe the
        time just before H, so each row averages the 30 minutes ending at H. Columns: lwd mean, sd, min, max,
        t2, rh, n minutes.
The hourly table stays outside the repo (BSRN asks users to obtain data from the archive and cite it); the repo
only gets the result tables of scripts/bsrn_check.py.
"""
import os
import re
import sys
import time
import pathlib

import numpy as np
import pandas as pd
import requests

sys.stdout.reconfigure(encoding="utf-8")
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "bsrn_yus"
CACHE.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "research-script"}
SEARCH = "https://www.pangaea.de/advanced/search.php"
WINDOW_MIN = 30


def month_list():
    r = requests.get(SEARCH, params={"q": '"Basic measurements of radiation at station Yushan"', "count": 500}, headers=UA, timeout=60)
    r.raise_for_status()
    out = {}
    for x in r.json()["results"]:
        m = re.search(r"Basic measurements of radiation at station Yushan \((\d{4}-\d{2})\)", x["html"])
        if m:
            out[m.group(1)] = x["URI"].replace("doi:", "")
    return dict(sorted(out.items()))


def fetch():
    months = month_list()
    print(len(months), "months listed:", list(months)[0], "..", list(months)[-1], flush=True)
    for ym, doi in months.items():
        p = CACHE / f"{ym}.txt"
        if p.exists() and p.stat().st_size > 10000:
            continue
        for attempt in range(4):
            r = requests.get(f"https://doi.pangaea.de/{doi}", params={"format": "textfile"}, headers=UA, timeout=180)
            if r.status_code == 200 and r.text.startswith("/*"):
                p.write_text(r.text, encoding="utf-8"); print("got", ym, len(r.text) // 1024, "KB", flush=True)
                break
            print("retry", ym, r.status_code, flush=True); time.sleep(30 * (attempt + 1))
        time.sleep(3)


def read_month(p):
    txt = p.read_text(encoding="utf-8")
    body = txt[txt.index("*/") + 3:]
    d = pd.read_csv(pd.io.common.StringIO(body), sep="\t", parse_dates=["Date/Time"])
    ren = {"Date/Time": "utc", "LWD [W/m**2]": "lwd", "LWD std dev [W/m**2]": "lwd_sd1", "T2 [°C]": "t2", "RH [%]": "rh"}
    d = d.rename(columns=ren)
    for c in ("lwd", "lwd_sd1", "t2", "rh"):
        if c not in d:
            d[c] = np.nan
    return d[["utc", "lwd", "lwd_sd1", "t2", "rh"]]


def build():
    parts = [read_month(p) for p in sorted(CACHE.glob("????-??.txt"))]
    m = pd.concat(parts).drop_duplicates("utc").set_index("utc").sort_index()
    m.index = m.index + pd.Timedelta(hours=8)                 # LST
    m.loc[(m.lwd < 50) | (m.lwd > 500), "lwd"] = np.nan         # physically impossible at 3,858 m
    # window: the WINDOW_MIN minutes ending at each full hour H (minute stamps H-29 .. H)
    lab = (m.index + pd.Timedelta(minutes=59)).floor("h")
    keep = (lab - m.index) < pd.Timedelta(minutes=WINDOW_MIN)
    g = m[keep].groupby(lab[keep])
    h = pd.DataFrame({"lwd": g.lwd.mean(), "lwd_sd": g.lwd.std(), "lwd_min": g.lwd.min(), "lwd_max": g.lwd.max(),
                      "lwd_sd1": g.lwd_sd1.mean(), "t2": g.t2.mean(), "rh": g.rh.mean(), "n": g.lwd.count()})
    h = h[h.n >= WINDOW_MIN * 0.8]
    h.index.name = "time"
    h.round(3).to_csv(CACHE / "yus_hourly.csv.gz")
    print("minutes", len(m), "| hourly rows", len(h), h.index.min(), "..", h.index.max())
    print(h.groupby(h.index.year).n.count().to_string())


if __name__ == "__main__":
    if "--build-only" not in sys.argv:
        fetch()
    build()
