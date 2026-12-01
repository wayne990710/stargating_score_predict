# -*- coding: utf-8 -*-
"""Week 11: Himawari-8/9 AHI cloud mask and cloud-top height as a third, independent night-time source.

Input  : data/processed/himawari/ahi_points.csv.gz (scripts/fetch_himawari.py; LST 20, 21, 00, 04; 2020-2024)
A. Yushan 20/21 LST 2020-2021: AHI vs the manual cloud truth (how good is AHI at night on a 3,844 m peak?).
B. Lulin 2020-2024 (LST 20, 00, 04): AHI vs Boltwood cloud sensor vs dew-point-depression rule vs ERA5 mid+high cloud.
   Key question (research question 3): on summer hours that the sensor and the rule both call clear, does AHI see
   cloud, and is it high cloud (top >= 7 km)?
C. Yushan late night (00, 04 LST) 2020-2024: AHI vs rule vs ERA5 by season (no manual truth after 2021).
AHI clear (main, fixed before looking): share of probably-cloudy/cloudy pixels in the 5x5 window (~10 km) <= 0.2,
the same "<= 2/10" cut as the manual truth. Centre pixel, 3x3 and 7x7 are sensitivity checks. The window also absorbs
most of the parallax shift of high cloud (top 14 km seen from 140.7E shifts by a few pixels).
Rule and ERA5 thresholds are the Yushan ones (dpd >= 2.21 degC and no rain in 3 h; ERA5 mid+high <= 0.27).
Lulin raw data are not published; only aggregated statistics are written.
Outputs: results/tables/week11_himawari_*.csv
"""
import sys
import pathlib

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from hehuan import config as C, validate as V, era5 as E   # noqa: E402

T = C.RESULTS / "tables"
DPD_T, EMH_T, CUT = 2.21, 0.27, 0.2
RNG = np.random.default_rng(20261201)
pd.set_option("display.width", 250)


def season_of(m):
    return np.select([np.isin(m, [6, 7, 8, 9]), np.isin(m, [10, 11, 12, 1, 2, 3])], ["夏半年 6–9 月", "冬半年 10–3 月"], "4–5 月")


def auc(y, s):
    ok = pd.notna(y) & pd.notna(s)
    y = np.asarray(y[ok], bool)
    return roc_auc_score(y, np.asarray(s[ok], float)) if 0 < y.sum() < len(y) else np.nan


def day_block_ci(d, fn, n=1000):
    days = d.index.normalize(); parts = {k: g for k, g in d.groupby(days)}; keys = list(parts)
    vals = [fn(pd.concat([parts[k] for k in RNG.choice(keys, len(keys))])) for _ in range(n)]
    return np.nanpercentile(vals, [2.5, 97.5])


def load_ahi(prefix):
    a = pd.read_csv(ROOT / "data" / "processed" / "himawari" / "ahi_points.csv.gz", parse_dates=["time_utc", "time_lst"])
    a = a.set_index("time_lst").sort_index()
    cols = [c for c in a.columns if c.startswith(prefix + "_")]
    out = a[cols].rename(columns=lambda c: c[len(prefix) + 1:])
    out["sat"] = a["sat"]
    for k in ("c", "3", "5", "7"):
        out[f"ahi{k}"] = out[f"cloudy{k}"] <= CUT
    return out.dropna(subset=["cloudy5"])


def kblock(g, truth, pred):
    m = V.metrics(g[truth].astype(bool), g[pred].astype(bool))
    return dict(n=m["n"], truth_clear=m["pos_rate"], pred_clear=m["pred_rate"], precision=m["precision"], recall=m["recall"], kappa=m["kappa"])


def part_a():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    d = V.prepare(nh, (20, 21))
    d = d[(d.year >= 2020) & (d.year <= 2021)]
    d = d.join(load_ahi("467550"), how="inner")
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["era5"] = d["e_mh"] <= EMH_T
    print(f"=== A. Yushan 20/21 LST 2020-2021: {len(d)} hours with manual truth and AHI, clear share {d.y.mean():.3f}")
    rows = []
    for name, col in (("AHI 中心像素", "ahic"), ("AHI 3x3", "ahi3"), ("AHI 5x5（主要）", "ahi5"), ("AHI 7x7", "ahi7"),
                      ("露點差規則", "rule"), ("ERA5 中雲與高雲", "era5")):
        r = dict(source=name, **kblock(d, "y", col))
        lo, hi = day_block_ci(d, lambda s, c=col: V.kappa(s["y"], s[c].astype(bool)), 500)
        r.update(kappa_lo=lo, kappa_hi=hi)
        rows.append(r)
    a1 = pd.DataFrame(rows)
    a1["auc"] = [auc(d.y, -d.cloudyc), auc(d.y, -d.cloudy3), auc(d.y, -d.prob5),
                 auc(d.y, -d.cloudy7), auc(d.y, np.where(d.no_rain3, d.dpd, -99)), auc(d.y, -d.e_mh)]
    # combined: rule AND AHI (surface humidity + something that sees cloud above the station)
    d["rule_and_ahi"] = d["rule"] & d["ahi5"]
    a1 = pd.concat([a1, pd.DataFrame([dict(source="規則且 AHI 5x5 皆晴", **kblock(d, "y", "rule_and_ahi"))])])
    a1.round(3).to_csv(T / "week11_himawari_yushan_truth.csv", index=False, encoding="utf-8-sig")
    print(a1.round(3).to_string())
    by = []
    for s, g in d.groupby(season_of(d.month)):
        by += [dict(season=s, source=n, **kblock(g, "y", c)) for n, c in (("AHI 5x5", "ahi5"), ("規則", "rule"), ("ERA5", "era5"))]
    b = pd.DataFrame(by); b.round(3).to_csv(T / "week11_himawari_yushan_truth_by_season.csv", index=False, encoding="utf-8-sig")
    print(b.round(3).to_string())


def lulin_frame():
    L = pd.read_csv(C.PROCESSED / "lulin" / "lulin_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    L["no_rain3"] = L["rain_3h_known"].astype(bool) & (L["rain_3h"] == 0)
    L["rule"] = (L["dpd"] >= DPD_T) & L["no_rain3"]
    L["sensor"] = (L["sky_med"] <= -20) & ~L["wet_any"].astype(bool)
    e = E.load("467530")[["e_mh", "e_hcc", "e_mcc", "e_lcc"]]
    L = L.join(e, how="left").join(load_ahi("lulin"), how="inner")
    L["era5"] = L["e_mh"] <= EMH_T
    L = L[L["dpd"].notna() & L["rain_3h_known"].astype(bool) & L["e_mh"].notna() & L["sky_med"].notna()]
    L["year"], L["month"], L["hour"] = L.index.year, L.index.month, L.index.hour
    L["season"] = season_of(L["month"])
    L["half"] = np.where(L["hour"] >= 20, "前半夜 20 時", "後半夜 00、04 時")
    return L


def part_b():
    L = lulin_frame()
    print(f"\n=== B. Lulin {L.index.min():%Y-%m}..{L.index.max():%Y-%m}: {len(L)} hours with sensor, rule, ERA5 and AHI")
    src = (("雲感測器", "sensor"), ("露點差規則", "rule"), ("ERA5 中雲與高雲", "era5"), ("AHI 5x5", "ahi5"))
    # B1 clear share by season x hour
    b1 = L.groupby(["season", "hour"]).apply(lambda g: pd.Series({"n": len(g), **{n: g[c].mean() for n, c in src}}))
    b1 = b1.reindex([20, 0, 4], level="hour")
    b1.round(3).to_csv(T / "week11_himawari_lulin_clear_by_season_hour.csv", encoding="utf-8-sig")
    print(b1.round(3).to_string())
    # B2 July and August by hour
    b2 = L[L.month.isin([7, 8])].groupby(["month", "hour"]).apply(lambda g: pd.Series({"n": len(g), **{n: g[c].mean() for n, c in src},
                                                                                       "AHI 高雲像素比例": g["frac_high5"].mean()}))
    b2 = b2.reindex([20, 0, 4], level="hour")
    b2.round(3).to_csv(T / "week11_himawari_lulin_jul_aug.csv", encoding="utf-8-sig")
    print(b2.round(3).to_string())
    # B3 agreement with the sensor and with the rule
    rows = []
    for (s, h), g in list(L.groupby(["season", "half"])) + [(("全年", "整夜"), L)]:
        r = dict(season=s, half=h, n=len(g))
        for n, c in (("rule", "rule"), ("era5", "era5"), ("ahi", "ahi5")):
            r[f"kappa_sensor_{n}"] = V.kappa(g["sensor"], g[c])
        r["kappa_rule_ahi"] = V.kappa(g["rule"], g["ahi5"])
        r["kappa_era5_ahi"] = V.kappa(g["era5"], g["ahi5"])
        rows.append(r)
    b3 = pd.DataFrame(rows); b3.round(3).to_csv(T / "week11_himawari_lulin_kappa.csv", index=False, encoding="utf-8-sig")
    print(b3.round(3).to_string())
    # B4 the key question: summer hours where sensor and rule are both clear
    rows = []
    for s, g0 in L.groupby("season"):
        for lab, g in (("雲感測器與規則都判晴", g0[g0.sensor & g0.rule]),
                       ("兩者都判晴但 ERA5 判不晴", g0[g0.sensor & g0.rule & ~g0.era5]),
                       ("雲感測器與規則都判不晴", g0[~g0.sensor & ~g0.rule])):
            if len(g) == 0:
                continue
            for half, gg in list(g.groupby("half")) + [("整夜", g)]:
                rows.append(dict(season=s, group=lab, half=half, n=len(gg), ahi_clear=gg["ahi5"].mean(),
                                 ahi_cloudy_frac_mean=gg["cloudy5"].mean(), ahi_high_frac_mean=gg["frac_high5"].mean(),
                                 share_hours_ahi_high_ge_half=(gg["frac_high5"] >= 0.5).mean(),
                                 ahi_mid_frac_mean=gg["frac_mid5"].mean(), ahi_low_frac_mean=gg["frac_low5"].mean(),
                                 cth_median_when_cloudy=gg["cth_med5"].median(), era5_hcc_median=gg["e_hcc"].median(),
                                 era5_mcc_median=gg["e_mcc"].median()))
    b4 = pd.DataFrame(rows); b4.round(3).to_csv(T / "week11_himawari_lulin_when_both_clear.csv", index=False, encoding="utf-8-sig")
    print(b4.round(3).to_string())
    # B5 ERA5 high cloud vs AHI high cloud, summer, by hour
    sm = L[L.season == "夏半年 6–9 月"]
    b5 = sm.groupby("hour").apply(lambda g: pd.Series({"n": len(g), "era5_hcc_mean": g.e_hcc.mean(), "ahi_high_frac_mean": g.frac_high5.mean(),
                                                         "corr_era5hcc_ahihigh": g.e_hcc.corr(g.frac_high5),
                                                         "auc_ahi_vs_sensor": auc(g.sensor, -g.cloudy5)})).reindex([20, 0, 4])
    b5.round(3).to_csv(T / "week11_himawari_lulin_summer_high_cloud.csv", encoding="utf-8-sig")
    print(b5.round(3).to_string())
    # sensitivity: window size
    sens = pd.DataFrame([dict(window=k, season=s, kappa_sensor=V.kappa(g["sensor"], g[f"ahi{k}"]), ahi_clear=g[f"ahi{k}"].mean())
                         for k in ("c", "3", "5", "7") for s, g in L.groupby("season")])
    sens.round(3).to_csv(T / "week11_himawari_lulin_window_sensitivity.csv", index=False, encoding="utf-8-sig")
    print(sens.round(3).to_string())


def part_c():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    nh = nh[(nh.index.year >= 2020) & (nh.index.year <= 2024)]
    d = nh.join(load_ahi("467550"), how="inner")
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["era5"] = d["e_mh"] <= EMH_T
    d = d[d.dpd.notna() & d.e_mh.notna()]
    d["season"] = season_of(d.index.month); d["hour"] = d.index.hour
    c = d.groupby(["season", "hour"]).apply(lambda g: pd.Series({"n": len(g), "規則": g.rule.mean(), "ERA5": g.era5.mean(), "AHI 5x5": g.ahi5.mean(),
                                                                  "kappa_rule_ahi": V.kappa(g.rule, g.ahi5), "AHI 高雲像素比例": g.frac_high5.mean()}))
    c = c.reindex([20, 21, 0, 4], level="hour")
    c.round(3).to_csv(T / "week11_himawari_yushan_late_night.csv", encoding="utf-8-sig")
    print("\n=== C. Yushan 2020-2024 by season and hour"); print(c.round(3).to_string())


if __name__ == "__main__":
    part_a(); part_b(); part_c()
