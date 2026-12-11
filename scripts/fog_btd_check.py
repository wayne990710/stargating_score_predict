# -*- coding: utf-8 -*-
"""Night fog from the Himawari 3.9 minus 10.4 um brightness-temperature difference (docs/DECISIONS.md D25,
criteria fixed before fetching). Trial only: the source papers of the method have not been read yet.

Input : cache %LOCALAPPDATA%/hehuan_cache/himawari_fog/ (scripts/fetch_himawari_fog.py; B07 and B13, 20 and 21 LST, 2020-2021).
Truth : manual visibility < 1 km or sky obscured (same as D19, scope_check.manned).
Tests : 1. AUC of BTD for "station inside cloud or fog", next to the dew-point depression on the same hours.
        2. The same on near-saturated hours only (dew-point depression < 0.74 C): can BTD tell fog from no fog there?
        Thresholds -1, -2 (main), -3 K: kappa, hit rate, false-alarm rate. 3x3 mean as sensitivity.
        Subset without colder cloud above (BT13 not more than 15 K below the station air temperature).
Output: results/tables/fogbtd_*.csv
"""
import os
import sys
import glob
import pathlib

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V   # noqa: E402
import himawari_check as H                     # noqa: E402
import scope_check as S                        # noqa: E402

CACHE = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "himawari_fog"
T = C.RESULTS / "tables"
R0, C0 = 1514, 1773
STN = (("467530", "阿里山", (1519, 1779)), ("467550", "玉山", (1520, 1785)))
MAIN, SENS, FOG_T, COLD = -2.0, (-1.0, -2.0, -3.0), 0.74, 15.0
RNG = np.random.default_rng(20261211)
pd.set_option("display.width", 250)


def load():
    rows = []
    for f in sorted(glob.glob(str(CACHE / "*" / "*.npz"))):
        z = np.load(f)
        b7 = z["B07"].astype(float) / 100; b13 = z["B13"].astype(float) / 100
        b7[b7 == 0] = np.nan; b13[b13 == 0] = np.nan
        r = {"time": pd.to_datetime(pathlib.Path(f).stem, format="%Y%m%d_%H%M") + pd.Timedelta(hours=8)}
        for s, _, (i, j) in STN:
            i, j = i - R0, j - C0
            r[f"{s}_btd"] = b7[i, j] - b13[i, j]
            r[f"{s}_btd3"] = np.nanmean((b7 - b13)[i - 1:i + 2, j - 1:j + 2])
            r[f"{s}_bt13"] = b13[i, j]
        rows.append(r)
    return pd.DataFrame(rows).set_index("time")


def ci(d, fn, n=1000):
    """95 % interval resampling whole days (same idea as himawari_check.day_block_ci, on row positions so it is fast)."""
    g = pd.Series(np.arange(len(d))).groupby(d.index.normalize().to_numpy()).apply(np.array).tolist()
    v = [fn(d.iloc[np.concatenate([g[i] for i in RNG.integers(0, len(g), len(g))])]) for _ in range(n)]
    lo, hi = np.nanpercentile(v, [2.5, 97.5])
    return round(float(lo), 3), round(float(hi), 3)


def auc_row(d, label, name):
    r = dict(station=name, subset=label, n=len(d), fog=int(d.fog.sum()), fog_share=d.fog.mean())
    if d.fog.sum() < 10 or (~d.fog).sum() < 10:
        return r
    for k, col, sign in (("btd", "btd", -1), ("btd3", "btd3", -1), ("dpd", "dpd", -1)):
        r[f"auc_{k}"] = H.auc(d.fog, sign * d[col])
        r[f"auc_{k}_lo"], r[f"auc_{k}_hi"] = ci(d, lambda s, c=col, g=sign: H.auc(s.fog, g * s[c]))
    r["btd_med_fog"], r["btd_med_nofog"] = d.btd[d.fog].median(), d.btd[~d.fog].median()
    return r


def main():
    a = load()
    print(f"{len(a)} time steps, {a.index.min()} .. {a.index.max()}")
    aucs, ths = [], []
    for s, name, _ in STN:
        d = S.manned(s); d = d[d.year >= 2020]
        d = d.join(a[[f"{s}_btd", f"{s}_btd3", f"{s}_bt13"]].rename(columns=lambda c: c[len(s) + 1:]), how="inner")
        d = d.dropna(subset=["btd", "dpd"]); d["fog"] = d.fog.astype(bool)
        d["no_cold_above"] = (d.t_air + 273.15 - d.bt13) <= COLD
        sets = (("全部", d), ("接近飽和（露點差 < 0.74 °C）", d[d.dpd < FOG_T]), ("上方沒有較冷的雲", d[d.no_cold_above]),
                ("接近飽和且上方沒有較冷的雲", d[(d.dpd < FOG_T) & d.no_cold_above]))
        for label, g in sets:
            aucs.append(auc_row(g, label, name))
            for th in SENS:
                p = g.btd <= th
                if g.fog.sum() >= 10:
                    m = V.metrics(g.fog, p)
                    ths.append(dict(station=name, subset=label, btd_le=th, n=len(g), flagged=p.mean(), kappa=V.kappa(g.fog, p),
                                    hit=(p & g.fog).sum() / g.fog.sum(), false_alarm=(p & ~g.fog).sum() / (~g.fog).sum(),
                                    precision=(p & g.fog).sum() / max(p.sum(), 1)))
        p = d.dpd < FOG_T
        ths.append(dict(station=name, subset="全部（露點差 < 0.74 °C 當對照）", btd_le=np.nan, n=len(d), flagged=p.mean(), kappa=V.kappa(d.fog, p),
                        hit=(p & d.fog).sum() / d.fog.sum(), false_alarm=(p & ~d.fog).sum() / (~d.fog).sum(), precision=(p & d.fog).sum() / max(p.sum(), 1)))
    for df, n in ((pd.DataFrame(aucs), "auc"), (pd.DataFrame(ths), "thresholds")):
        df.round(3).to_csv(T / f"fogbtd_{n}.csv", index=False, encoding="utf-8-sig"); print(f"\n=== {n}"); print(df.round(3).to_string())


if __name__ == "__main__":
    main()
