# -*- coding: utf-8 -*-
"""Himawari-8 B13 / B15 brightness temperature for 2015-07 .. 2019-12, same box and cache as fetch_himawari_bt.py.

Before 2019-12 the AWS archive holds each band as ONE full-disk file (S0101, about 24 MB bz2) instead of ten segments.
The box (rows 1484-1525 of 5500) sits in the first 28 % of the uncompressed file, so the file is requested in pieces
(HTTP range) and decompressed as a stream until the rows are complete: about 6 MB instead of 24.
Times: default LST 20, 21 (UTC 12, 13); pass --late for LST 00, 04 (UTC 16, 20).
usage: python scripts/fetch_himawari_bt_early.py [start end] [--late]
"""
import os
import sys
import bz2
import time
import struct
import pathlib
import datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ahi_hsd  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "himawari_bt"
ROWS, COLS = (1484, 1526), (1777, 1810)
BANDS = ("B13", "B15")
UTC_HOURS = (16, 20) if "--late" in sys.argv else (12, 13)
NCOL = 5500
NEED = 4096 + ROWS[1] * NCOL * 2          # header is well under 4096 bytes
FIRST, STEP = 6_200_000, 600_000
S = requests.Session()
S.mount("https://", requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16))


def path(t):
    return CACHE / f"{t:%Y%m}" / f"{t:%Y%m%d_%H%M}.npz"


def partial(url):
    """Decompressed head of the file, long enough to hold rows up to ROWS[1]. None when the file does not exist."""
    dec = bz2.BZ2Decompressor(); out = bytearray(); pos = 0; size = FIRST
    while len(out) < NEED:
        r = S.get(url, headers={"Range": f"bytes={pos}-{pos + size - 1}"}, timeout=180)
        if r.status_code == 404:
            return None
        if r.status_code not in (200, 206):
            raise IOError(f"HTTP {r.status_code}")
        data = r.content
        while data:                                       # the files are many bz2 streams joined end to end
            out += dec.decompress(data)
            if not dec.eof:
                break
            data = dec.unused_data; dec = bz2.BZ2Decompressor()
        if r.status_code == 200 or len(r.content) < size or len(out) >= NEED:
            break
        pos += size; size = STEP
    return bytes(out)


def bt_from_head(raw):
    hdr_len = struct.unpack_from("<I", raw, 70)[0]
    n = ROWS[1]                                           # pretend the file ends after the last row we need
    body = raw[hdr_len: hdr_len + n * NCOL * 2]
    if len(body) < n * NCOL * 2:
        raise IOError("short file")
    raw2 = bytearray(raw[:hdr_len]) + body
    for no, off, ln in ahi_hsd._blocks(raw):
        if no == 2:
            _, _, bits, ncol, nline = struct.unpack_from("<BHHHH", raw, off)
            assert ncol == NCOL, ncol
            struct.pack_into("<BHHHH", raw2, off, 2, ln, bits, ncol, n)
    return ahi_hsd.read_bt(bytes(raw2), ROWS, COLS)["bt"]


def one(t):
    out = {}
    for band in BANDS:
        url = (f"https://noaa-himawari8.s3.amazonaws.com/AHI-L1b-FLDK/{t:%Y/%m/%d/%H%M}/"
               f"HS_H08_{t:%Y%m%d_%H%M}_{band}_FLDK_R20_S0101.DAT.bz2")
        for attempt in range(4):
            try:
                raw = partial(url)
                if raw is None:
                    return t, f"missing {band}"
                bt = bt_from_head(raw)
                out[band] = np.where(np.isfinite(bt), np.round(bt * 100), 0).astype(np.uint16)
                break
            except Exception as e:
                err = repr(e)[:150]; time.sleep(3 * (attempt + 1))
        else:
            return t, f"error {band} {err}"
    out["sat"] = np.array(8)
    p = path(t); p.parent.mkdir(exist_ok=True); np.savez_compressed(p, **out)
    return t, "ok"


def main(start="2015-07-07", end="2019-12-08"):
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    miss_file = CACHE / "missing.txt"
    known = set(miss_file.read_text(encoding="utf-8").split("\n")) if miss_file.exists() else set()
    todo = [dt.datetime(d.year, d.month, d.day, hh) for d in (d0 + dt.timedelta(n) for n in range((d1 - d0).days + 1)) for hh in UTC_HOURS]
    todo = [t for t in todo if not path(t).exists() and f"{t:%Y%m%d_%H%M}" not in known]
    print(f"{len(todo)} to fetch", flush=True)
    t0 = time.time(); n = 0; bad = []
    with ThreadPoolExecutor(12) as ex, miss_file.open("a", encoding="utf-8") as fm:
        for fut in as_completed([ex.submit(one, t) for t in todo]):
            t, status = fut.result(); n += 1
            if status.startswith("missing"):
                fm.write(f"{t:%Y%m%d_%H%M}\n"); fm.flush()
            elif status != "ok":
                bad.append((t, status))
            if n % 200 == 0:
                print(f"{n}/{len(todo)}  {time.time() - t0:.0f}s  errors {len(bad)}", flush=True)
    print("done", n, "| errors (will retry next run):", len(bad), bad[:5])


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    main(*a[:2]) if len(a) >= 2 else main()
