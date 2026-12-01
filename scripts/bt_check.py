# -*- coding: utf-8 -*-
"""Check our own brightness-temperature cloud tests (scripts/ahi_bt_cloud.py) the same way the cloud product
was checked in scripts/himawari_check.py.

A. Yushan 20/21 LST 2020-2021 against the manual cloud truth: BT tests (main, fixed beforehand), the sensitivity grid,
   next to the NOAA cloud product, the dew-point-depression rule and "rule and BT".
B. Lulin 2020-2024 (needs the full download): BT vs the cloud sensor by season and half night, and on summer hours
   that the sensor and the rule both call clear, how often BT sees cloud and how much of it is thin cirrus only.
C. Hehuanshan 2020-2024 (needs the full download): monthly clear share, rule and BT.
Only aggregated statistics are written (Lulin raw data are not published).
usage: python scripts/bt_check.py [A] [B] [C]     (default: all parts whose data are present)
"""
import sys
import pathlib

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V   # noqa: E402
import himawari_check as H                     # noqa: E402

T = C.RESULTS / "tables"
DPD_T, CUT = 2.21, 0.2
pd.set_option("display.width", 250)


def load_bt(prefix):
    a = pd.read_csv(ROOT / "data" / "processed" / "himawari" / "ahi_bt_points.csv.gz", parse_dates=["time_utc", "time_lst"])
    a = a.set_index("time_lst").sort_index()
    out = a[[c for c in a.columns if c.startswith(prefix + "_")]].rename(columns=lambda c: c[len(prefix) + 1:])
    out = out.dropna(subset=["cloudy5"])
    out["bt5"] = out["cloudy5"] <= CUT
    for c in [c for c in out.columns if c.startswith("cloudy5_")]:
        out["bt5" + c[len("cloudy5"):]] = out[c] <= CUT
    return out


def part_a():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    d = V.prepare(nh, (20, 21))
    d = d[(d.year >= 2020) & (d.year <= 2021)]
    d = d.join(H.load_ahi("467550")[["ahi5", "cloudy5"]].rename(columns={"cloudy5": "prod_cloudy5"}), how="inner")
    d = d.join(load_bt("467550"), how="inner")
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["era5"] = d["e_mh"] <= H.EMH_T
    d["cold_only"] = d["cold5"] <= CUT
    d["rule_and_bt"] = d["rule"] & d["bt5"]
    print(f"=== A. Yushan 20/21 LST 2020-2021: {len(d)} hours with truth, cloud product and BT; truth clear {d.y.mean():.3f}")
    rows = []
    for name, col in (("亮溫 冷測試＋分裂窗（主要）", "bt5"), ("亮溫 只用冷測試", "cold_only"), ("NOAA 雲產品 5x5", "ahi5"),
                      ("露點差判定規則", "rule"), ("ERA5 中雲與高雲", "era5"), ("規則且亮溫皆晴", "rule_and_bt")):
        r = dict(source=name, **H.kblock(d, "y", col))
        lo, hi = H.day_block_ci(d, lambda s, c=col: V.kappa(s["y"], s[c].astype(bool)), 500)
        rows.append(dict(r, kappa_lo=lo, kappa_hi=hi))
    a = pd.DataFrame(rows)
    a["auc"] = [H.auc(d.y, -d.cloudy5), H.auc(d.y, -d.cold5), H.auc(d.y, -d.prod_cloudy5),
                H.auc(d.y, np.where(d.no_rain3, d.dpd, -99)), H.auc(d.y, -d.e_mh), np.nan]
    a.round(3).to_csv(T / "bt_cloud_yushan_truth.csv", index=False, encoding="utf-8-sig")
    print(a.round(3).to_string())
    sens = pd.DataFrame([dict(cold_K=float(c.split("_")[1][1:]), split_K=float(c.split("_")[2][1:]), **H.kblock(d, "y", c))
                         for c in d.columns if c.startswith("bt5_c")])
    sens.round(3).to_csv(T / "bt_cloud_yushan_sensitivity.csv", index=False, encoding="utf-8-sig")
    print(sens.round(3).to_string())
    by = []
    for s, g in d.groupby(H.season_of(d.month)):
        by += [dict(season=s, source=n, **H.kblock(g, "y", c)) for n, c in
               (("亮溫", "bt5"), ("雲產品", "ahi5"), ("規則", "rule"), ("規則且亮溫", "rule_and_bt"))]
        g2 = g[~g.y]
        by.append(dict(season=s, source="觀測不晴時只被分裂窗抓到的比例", n=len(g2),
                       truth_clear=float(((g2.thin5 > 0) & (g2.cold5 <= CUT) & ~g2.bt5).mean())))
    b = pd.DataFrame(by); b.round(3).to_csv(T / "bt_cloud_yushan_truth_by_season.csv", index=False, encoding="utf-8-sig")
    print(b.round(3).to_string())


def part_b():
    L = H.lulin_frame().join(load_bt("lulin")[["bt5", "cloudy5", "thin5", "cold5"]].rename(columns=lambda c: "b_" + c), how="inner")
    rows = []
    for (s, half), g in list(L.groupby(["season", "half"])) + [(("全年", "整夜"), L)]:
        both = g[g.sensor & g.rule]
        rows.append(dict(season=s, half=half, n=len(g), sensor=g.sensor.mean(), rule=g.rule.mean(), bt=g.b_bt5.mean(),
                         product=g.ahi5.mean(), kappa_bt_sensor=V.kappa(g.sensor, g.b_bt5),
                         kappa_product_sensor=V.kappa(g.sensor, g.ahi5), kappa_bt_product=V.kappa(g.ahi5, g.b_bt5),
                         both_ground_clear_n=len(both), bt_clear_when_both=both.b_bt5.mean(),
                         thin_only_ge_half_when_both=((both.b_thin5 >= 0.5) & (both.b_cold5 <= CUT)).mean()))
    b = pd.DataFrame(rows); b.round(3).to_csv(T / "bt_cloud_lulin.csv", index=False, encoding="utf-8-sig")
    print("\n=== B. Lulin 2020-2024: BT vs sensor, rule, cloud product"); print(b.round(3).to_string())
    m = L[L.month.isin([7, 8])].groupby("hour")[["sensor", "rule", "b_bt5", "ahi5", "era5"]].mean().reindex([20, 0, 4])
    m.round(3).to_csv(T / "bt_cloud_lulin_jul_aug.csv", encoding="utf-8-sig")
    print(m.round(3).to_string())


def part_c():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "C0H9C0_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    d = nh[(nh.index.year >= 2020) & (nh.index.year <= 2024)].join(load_bt("C0H9C0"), how="inner")
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d = d[d.dpd.notna() & d.rain_3h_known.astype(bool)]
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["month"], d["hour"] = d.index.month, d.index.hour
    d["both"] = d.rule & d.bt5
    ev = d[d.hour.isin([20, 21])].groupby("night").filter(lambda g: len(g) == 2)
    e = ev.groupby("night").agg(month=("month", "first"), rule=("rule", "all"), bt=("bt5", "all"), both=("both", "all"))
    c1 = e.groupby("month").agg(n_nights=("rule", "size"), rule=("rule", "mean"), bt=("bt", "mean"), rule_and_bt=("both", "mean"))
    late = d[d.hour.isin([0, 4])]
    c2 = late.groupby("month").agg(n_hours=("rule", "size"), rule=("rule", "mean"), bt=("bt5", "mean"), rule_and_bt=("both", "mean"),
                                    thin_only_ge_half=("thin5", lambda x: (x >= 0.5).mean()))
    c = pd.concat({"傍晚 20、21 時都晴（每晚）": c1, "後半夜 00、04 時（每小時）": c2}, axis=1)
    c.round(3).to_csv(T / "bt_cloud_hehuan_monthly.csv", encoding="utf-8-sig")
    print(f"\n=== C. Hehuanshan BT 2020-2024 ({len(d)} hours), kappa rule vs BT {V.kappa(d.rule, d.bt5):.3f}")
    print(c.round(2).to_string())


if __name__ == "__main__":
    parts = [p for p in sys.argv[1:] if p in "ABC"] or ["A", "B", "C"]
    for p in parts:
        {"A": part_a, "B": part_b, "C": part_c}[p]()
