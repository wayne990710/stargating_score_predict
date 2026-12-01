# -*- coding: utf-8 -*-
"""Minimal reader for Himawari-8/9 AHI Standard Data (HSD) segment files, infrared bands only.

Follows the JMA "Himawari Standard Data User's Guide" (v1.3): header blocks 1-11, then a uint16 count array.
Calibration: radiance = gain * count + constant, then the inverse Planck function gives the effective
brightness temperature Te, corrected by T = c0 + c1*Te + c2*Te^2 (block 5 coefficients).
Counts equal to the error or outside-scan values are returned as NaN.
Only what this project needs: band number, first line of the segment, projection constants and a BT array.
"""
import bz2
import struct

import numpy as np


def _blocks(buf):
    """Yield (block_no, offset, length) for every header block."""
    off = 0
    total = struct.unpack_from("<I", buf, 70)[0]          # block 1: total header length
    while off < total:
        no, ln = struct.unpack_from("<BH", buf, off)
        yield no, off, ln
        off += ln


def read_bt(raw, rows=None, cols=None):
    """raw: bytes of a .DAT or .DAT.bz2 file. rows/cols: absolute 0-based full-disk ranges (start, stop).
    Returns dict(band, first_line, sub_lon, cfac, lfac, coff, loff, bt=array) ; bt covers rows x cols."""
    if raw[:3] == b"BZh":
        raw = bz2.decompress(raw)
    info = {}
    for no, off, ln in _blocks(raw):
        if no == 1:
            hdr_len = struct.unpack_from("<I", raw, off + 70)[0]
        elif no == 2:
            _, _, bits, ncol, nline = struct.unpack_from("<BHHHH", raw, off)
        elif no == 3:
            sub_lon, cfac, lfac, coff, loff = struct.unpack_from("<dIIff", raw, off + 3)
            info.update(sub_lon=sub_lon, cfac=cfac, lfac=lfac, coff=coff, loff=loff)
        elif no == 5:
            band, wl, vbits, cerr, cout, gain, const = struct.unpack_from("<HdHHHdd", raw, off + 3)
            c0, c1, c2, C0, C1, C2, c, h, k = struct.unpack_from("<9d", raw, off + 3 + 2 + 8 + 2 * 3 + 16)
            info.update(band=band, wl=wl)
        elif no == 7:
            nseg, seg, first = struct.unpack_from("<BBH", raw, off + 3)
            info.update(segment=seg, first_line=first)
    cnt = np.frombuffer(raw, dtype="<u2", count=ncol * nline, offset=hdr_len).reshape(nline, ncol)
    r0 = info["first_line"] - 1                            # absolute 0-based row of the first line
    if rows is not None:
        cnt = cnt[rows[0] - r0: rows[1] - r0]
    if cols is not None:
        cnt = cnt[:, cols[0]: cols[1]]
    bad = (cnt == cerr) | (cnt == cout)
    rad = cnt.astype(float) * gain + const                 # W m-2 sr-1 um-1
    lam = wl * 1e-6
    with np.errstate(invalid="ignore", divide="ignore"):
        te = (h * c / (k * lam)) / np.log1p(2 * h * c * c / (lam ** 5 * rad * 1e6))
    bt = c0 + c1 * te + c2 * te * te
    bt[bad | (rad <= 0)] = np.nan
    info["bt"] = bt
    return info
