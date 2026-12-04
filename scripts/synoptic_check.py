# -*- coding: utf-8 -*-
"""How much of the Yushan evening clear / not clear is explained by the large-scale weather?

Why   : a third professor (interview 2026-12-04) said more than 80 % of mountain cloud is set by the synoptic weather
        and that ERA5 should be read over a large area, not at the mountain grid cell. This is a small check of that
        statement with the data we have; it does not change the research focus (station humidity).
Data  : truth = Yushan manual cloud at 20 and 21 LST, 2008-2021 (clear = cloud <= 2/10).
        Regional ERA5 = 13 points around Taiwan (scripts/fetch_era5_region.py), same hour.
Feature sets (all fixed here before running):
  season     : sin and cos of the day of year (what the calendar alone knows)
  circ       : sea-level pressure at the 13 points (minus the 13-point mean, plus the mean) and 10 m wind u, v
               (large-scale circulation only, no cloud or humidity variable)
  region     : circ + cloud cover (total, low, mid, high), 2 m RH and precipitation at the 12 points other than the
               one over the Central Range (large-area ERA5 without the mountain cell)
  cell       : ERA5 cloud, RH and precipitation at the Yushan grid cell (the e_* columns used so far)
  station    : dew-point depression, rain in the last 3 h (the two inputs of the rule)
  combinations: region+cell, station+season, station+region, station+region+cell
Model : HistGradientBoostingClassifier (depth 3, 200 trees, learning rate 0.05), leave-one-year-out. The same model is
        used for every set so that only the information differs. Scores on the pooled out-of-fold probabilities:
        AUC, Brier skill score against the monthly clear frequency of the training years (the share of the
        clear / not clear variance explained beyond the calendar month), and kappa at p >= 0.5.
        The fixed rule (dpd >= 2.21 and no rain in 3 h) is listed for reference.
Output: results/tables/synoptic_yushan_feature_sets.csv, synoptic_yushan_by_season.csv
"""
import sys
import pathlib

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V   # noqa: E402
import himawari_check as H                     # noqa: E402

T = C.RESULTS / "tables"
NP, CENTRE = 13, 4                               # point 4 = 23.75 N, 121.0 E (Central Range)
pd.set_option("display.width", 250)


def frame():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"],
                     low_memory=False)
    d = V.prepare(nh, (20, 21))
    d = d[(d.year >= 2008) & (d.year <= 2021)].dropna(subset=["dpd"])
    d = d[d["rain_3h_known"].astype(bool)]
    r = pd.read_csv(ROOT / "data" / "processed" / "era5" / "era5_region_evening.csv.gz", index_col="time", parse_dates=["time"])
    for i in range(NP):
        th = np.deg2rad(r[f"p{i}_wd"])
        r[f"p{i}_u"] = -r[f"p{i}_ws"] * np.sin(th); r[f"p{i}_v"] = -r[f"p{i}_ws"] * np.cos(th)
    msl = r[[f"p{i}_msl" for i in range(NP)]]
    r["msl_mean"] = msl.mean(axis=1)
    for i in range(NP):
        r[f"p{i}_dmsl"] = r[f"p{i}_msl"] - r["msl_mean"]
    d = d.join(r, how="inner")
    doy = d.index.dayofyear
    d["sin_doy"] = np.sin(2 * np.pi * doy / 365.25); d["cos_doy"] = np.cos(2 * np.pi * doy / 365.25)
    d["rain3"] = d["rain_3h"].astype(float)
    return d


def feature_sets():
    season = ["sin_doy", "cos_doy"]
    circ = ["msl_mean"] + [f"p{i}_{v}" for i in range(NP) for v in ("dmsl", "u", "v")]
    region = circ + [f"p{i}_{v}" for i in range(NP) if i != CENTRE for v in ("tcc", "lcc", "mcc", "hcc", "rh", "pr")]
    cell = ["e_tcc", "e_lcc", "e_mcc", "e_hcc", "e_rh", "e_precip"]
    station = ["dpd", "rain3"]
    return {"季節（只知道日期）": season, "大範圍環流（氣壓與風）": circ, "大範圍 ERA5（不含山區格點）": region,
            "山區格點 ERA5": cell, "大範圍加山區格點 ERA5": region + cell, "測站露點差與降水": station,
            "測站加季節": station + season, "測站加大範圍 ERA5": station + region,
            "測站加大範圍加山區格點": station + region + cell}


def oof(d, cols):
    p = pd.Series(np.nan, index=d.index)
    for yr in sorted(d.year.unique()):
        tr, te = d[d.year != yr], d[d.year == yr]
        m = HistGradientBoostingClassifier(max_depth=3, max_iter=200, learning_rate=0.05, random_state=0)
        m.fit(tr[cols], tr["y"]); p.loc[te.index] = m.predict_proba(te[cols])[:, 1]
    return p


def clim_oof(d):
    p = pd.Series(np.nan, index=d.index)
    for yr in sorted(d.year.unique()):
        tr, te = d[d.year != yr], d[d.year == yr]
        p.loc[te.index] = te.month.map(tr.groupby("month").y.mean()).to_numpy()
    return p


def score(y, p, ref):
    y = y.astype(float)
    return dict(n=len(y), auc=H.auc(y.astype(bool), p), bss=1 - ((p - y) ** 2).mean() / ((ref - y) ** 2).mean(),
                kappa=V.kappa(y.astype(bool), p >= 0.5))


if __name__ == "__main__":
    d = frame()
    print(f"Yushan 20/21 LST 2008-2021 with truth, station inputs and regional ERA5: {len(d)} hours; clear {d.y.mean():.3f}")
    ref = clim_oof(d)
    d["rule"] = (d["dpd"] >= 2.21) & d["no_rain3"]
    P, rows = {}, []
    for name, cols in feature_sets().items():
        P[name] = oof(d, cols)
        rows.append(dict(features=name, n_features=len(cols), **score(d.y, P[name], ref)))
        print(rows[-1], flush=True)
    rows.append(dict(features="固定規則（露點差 ≥ 2.21 且前 3 小時無雨）", n_features=2, n=len(d),
                     auc=H.auc(d.y, np.where(d.no_rain3, d.dpd, -99)), bss=np.nan, kappa=V.kappa(d.y, d.rule)))
    rows.append(dict(features="月氣候值（比較基準）", n_features=1, n=len(d), auc=H.auc(d.y, ref), bss=0.0, kappa=V.kappa(d.y, ref >= 0.5)))
    out = pd.DataFrame(rows); out.round(3).to_csv(T / "synoptic_yushan_feature_sets.csv", index=False, encoding="utf-8-sig")
    print(out.round(3).to_string())
    by = []
    for s, g in d.groupby(H.season_of(d.month)):
        for name in P:
            by.append(dict(season=s, features=name, **score(g.y, P[name].loc[g.index], ref.loc[g.index])))
    b = pd.DataFrame(by); b.round(3).to_csv(T / "synoptic_yushan_by_season.csv", index=False, encoding="utf-8-sig")
    print(b.round(3).to_string())
