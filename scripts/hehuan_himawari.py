# -*- coding: utf-8 -*-
"""Himawari-8/9 cloud product at Hehuanshan itself (second professor's reply: surface T/RH can only tell low cloud or fog
at the station, ERA5 is too coarse for a summit, use Himawari).

Hehuanshan (C0H9C0) has no cloud observation. Himawari was checked against the Yushan manual truth in scripts/himawari_check.py
(kappa 0.58, 2020-2021), so here it is the reference, not the truth.
Input : data/processed/himawari/ahi_points_hehuan.csv.gz (scripts/fetch_himawari.py --site hehuan; LST 20, 21, 00, 04;
        2020-2024), data/processed/night_hours/C0H9C0_night_hours.csv.gz, data/processed/hourly/C0H9C0_hourly.csv.gz
A. Agreement rule vs AHI at Hehuanshan by season and half night, next to the same numbers at Yushan (2020-2024),
   to see whether the Yushan rule behaves the same way at Hehuanshan.
B. Monthly clear share at Hehuanshan: rule, AHI, and "rule and AHI" (no low cloud or fog at the station and nothing
   seen above it), for the evening (20 and 21 both clear, per night) and late night (00, 04 hours).
C. Rule-clear hours at Hehuanshan: how often AHI sees cloud, and how often it is high cloud (top >= 7 km).
D. Humid hours (RH >= 98 %, no rain): AHI clear share, and whether 3-h cooling separates AHI-clear from AHI-cloudy.
E. Yushan-trained models (scripts/ml_check.py) applied unchanged at Hehuanshan 20/21 LST: within-month AUC against AHI.
AHI clear: cloudy share in the 5x5 window <= 0.2 (fixed in scripts/himawari_check.py). Rule: dpd >= 2.21 and no rain in 3 h.
Outputs: results/tables/hehuan_ahi_*.csv
"""
import sys
import pathlib
import warnings

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V   # noqa: E402
import ml_check as M                              # noqa: E402

T = C.RESULTS / "tables"
DPD_T, CUT, COOL_T = 2.21, 0.2, 3.7
pd.set_option("display.width", 250)


def season_of(m):
    return np.select([np.isin(m, [6, 7, 8, 9]), np.isin(m, [10, 11, 12, 1, 2, 3])], ["夏半年 6–9 月", "冬半年 10–3 月"], "4–5 月")


def auc(y, s):
    ok = pd.notna(y) & pd.notna(s)
    y = np.asarray(y[ok], bool)
    return roc_auc_score(y, np.asarray(s[ok], float)) if 0 < y.sum() < len(y) else np.nan


def load_ahi(fname, prefix):
    a = pd.read_csv(ROOT / "data" / "processed" / "himawari" / fname, parse_dates=["time_utc", "time_lst"]).set_index("time_lst").sort_index()
    out = a[[c for c in a.columns if c.startswith(prefix + "_")]].rename(columns=lambda c: c[len(prefix) + 1:])
    out["ahi5"] = out["cloudy5"] <= CUT
    return out.dropna(subset=["cloudy5"])


def frame(stn, fname):
    nh = pd.read_csv(C.PROCESSED / "night_hours" / f"{stn}_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    nh = nh[(nh.index.year >= 2020) & (nh.index.year <= 2024)]
    h = pd.read_csv(C.PROCESSED / "hourly" / f"{stn}_hourly.csv.gz", index_col=0, parse_dates=True, low_memory=False)
    h = h[~h.index.duplicated()].asfreq("h")
    d = nh.join(load_ahi(fname, stn), how="inner")
    d["dt3"] = (h["t_air"] - h["t_air"].shift(3)).reindex(d.index)
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["rule_cool"] = d["rule"] | (d["no_rain3"] & (d["dt3"] <= -COOL_T))
    d = d[d.dpd.notna() & d.rain_3h_known.astype(bool)]
    d["month"], d["hour"] = d.index.month, d.index.hour
    d["season"] = season_of(d.month)
    d["half"] = np.where(d.hour >= 20, "前半夜 20、21 時", "後半夜 00、04 時")
    return d


def part_a(hh, ys):
    rows = []
    for site, d in (("合歡山", hh), ("玉山", ys)):
        for (s, half), g in list(d.groupby(["season", "half"])) + [(("全年", "整夜"), d)]:
            rows.append(dict(site=site, season=s, half=half, n=len(g), rule_clear=g.rule.mean(), ahi_clear=g.ahi5.mean(),
                             kappa_rule_ahi=V.kappa(g.rule, g.ahi5), auc_dpd_vs_ahi=auc(g.ahi5, np.where(g.no_rain3, g.dpd, -99)),
                             rh98_share=(g.rh >= 98).mean()))
    a = pd.DataFrame(rows); a.round(3).to_csv(T / "hehuan_ahi_rule_vs_ahi.csv", index=False, encoding="utf-8-sig")
    print("=== A. rule vs AHI, Hehuanshan and Yushan 2020-2024"); print(a.round(3).to_string())


def part_b(d):
    ev = d[d.hour.isin([20, 21])]
    both = ev.groupby("night").filter(lambda g: len(g) == 2).groupby("night").agg(
        rule=("rule", "all"), ahi=("ahi5", "all"), both=("rule", "all"), month=("month", "first"))
    both["both"] = both["rule"] & both["ahi"]
    b1 = both.groupby("month").agg(n_nights=("rule", "size"), rule=("rule", "mean"), ahi=("ahi", "mean"), rule_and_ahi=("both", "mean"))
    late = d[d.hour.isin([0, 4])].assign(both=lambda x: x.rule & x.ahi5)
    b2 = late.groupby("month").agg(n_hours=("rule", "size"), rule=("rule", "mean"), ahi=("ahi5", "mean"), rule_and_ahi=("both", "mean"))
    b = pd.concat({"傍晚 20、21 時都晴（每晚）": b1, "後半夜 00、04 時（每小時）": b2}, axis=1)
    b.round(3).to_csv(T / "hehuan_ahi_monthly.csv", encoding="utf-8-sig")
    print("\n=== B. Hehuanshan monthly clear share 2020-2024"); print(b.round(2).to_string())
    # season x hour
    s = d.groupby(["season", "hour"]).apply(lambda g: pd.Series({"n": len(g), "rule": g.rule.mean(), "ahi": g.ahi5.mean(),
                                                                 "rule_and_ahi": (g.rule & g.ahi5).mean(), "ahi_high_frac": g.frac_high5.mean()}))
    s = s.reindex([20, 21, 0, 4], level="hour")
    s.round(3).to_csv(T / "hehuan_ahi_season_hour.csv", encoding="utf-8-sig")
    print(s.round(3).to_string())


def part_c(d):
    rows = []
    for (s), g0 in list(d.groupby("season")) + [("全年", d)]:
        g = g0[g0.rule]
        rows.append(dict(season=s, rule_clear_hours=len(g), ahi_clear=g.ahi5.mean(), ahi_high_ge_half=(g.frac_high5 >= 0.5).mean(),
                         ahi_low_mid_ge_half=((g.frac_low5 + g.frac_mid5) >= 0.5).mean(), cth_median_when_cloudy=g.cth_med5.median()))
    c = pd.DataFrame(rows); c.round(3).to_csv(T / "hehuan_ahi_rule_clear_what_ahi_sees.csv", index=False, encoding="utf-8-sig")
    print("\n=== C. Hehuanshan rule-clear hours: what AHI sees"); print(c.round(3).to_string())


def part_d(d):
    hum = d[(d.rh >= 98) & d.no_rain3]
    rows = [dict(group="全部潮濕小時", n=len(hum), ahi_clear=hum.ahi5.mean(), auc_cooling=auc(hum.ahi5, -hum.dt3),
                 dt3_median_ahi_clear=hum.loc[hum.ahi5, "dt3"].median(), dt3_median_ahi_cloudy=hum.loc[~hum.ahi5, "dt3"].median(),
                 cool_rule_flagged=(hum.dt3 <= -COOL_T).mean(),
                 precision_vs_ahi=hum.loc[hum.dt3 <= -COOL_T, "ahi5"].mean(), recall_vs_ahi=(hum.dt3 <= -COOL_T)[hum.ahi5].mean())]
    for h, g in hum.groupby("half"):
        rows.append(dict(group=h, n=len(g), ahi_clear=g.ahi5.mean(), auc_cooling=auc(g.ahi5, -g.dt3),
                         dt3_median_ahi_clear=g.loc[g.ahi5, "dt3"].median(), dt3_median_ahi_cloudy=g.loc[~g.ahi5, "dt3"].median(),
                         cool_rule_flagged=(g.dt3 <= -COOL_T).mean(),
                         precision_vs_ahi=g.loc[g.dt3 <= -COOL_T, "ahi5"].mean(), recall_vs_ahi=(g.dt3 <= -COOL_T)[g.ahi5].mean()))
    k = pd.DataFrame(rows)
    k["kappa_rule_ahi_all_hours"] = V.kappa(d.rule, d.ahi5)
    k["kappa_rule_cool_ahi_all_hours"] = V.kappa(d.rule_cool, d.ahi5)
    k.round(3).to_csv(T / "hehuan_ahi_humid_cooling.csv", index=False, encoding="utf-8-sig")
    print(f"\n=== D. Hehuanshan humid hours (RH >= 98 %, no rain): {len(hum)} of {len(d)} hours"); print(k.round(3).to_string())


def hehuan_features():
    stn = "C0H9C0"
    h = pd.read_csv(C.PROCESSED / "hourly" / f"{stn}_hourly.csv.gz", index_col=0, parse_dates=True, low_memory=False)
    h = h[~h.index.duplicated()].asfreq("h")
    f = pd.DataFrame(index=h.index)
    for c in ("dpd", "rh", "t_air", "wind", "rain_3h", "rain_6h", "rain_3h_known"):
        f[c] = pd.to_numeric(h[c], errors="coerce")
    mon = h.index.month
    f["t_anom"] = h["t_air"] - h.groupby(mon)["t_air"].transform("mean")
    f["p_anom"] = h["pres"] - h.groupby(mon)["pres"].transform("mean")
    wd = np.deg2rad(pd.to_numeric(h["wind_dir"], errors="coerce"))
    f["wd_sin"], f["wd_cos"] = np.sin(wd), np.cos(wd)
    f["dt3"] = h["t_air"] - h["t_air"].shift(3)
    f["ddpd3"] = h["dpd"] - h["dpd"].shift(3)
    f["drh3"] = h["rh"] - h["rh"].shift(3)
    f["dp3"] = h["pres"] - h["pres"].shift(3)
    f["dp24"] = h["pres"] - h["pres"].shift(24)
    f["cool12"] = h["t_air"] - h["t_air"].rolling(12, min_periods=8).max()
    f["m_sin"], f["m_cos"] = np.sin(2 * np.pi * mon / 12), np.cos(2 * np.pi * mon / 12)
    f["rain3_flag"] = np.where(f["rain_3h_known"].astype(bool), (f["rain_3h"] > 0).astype(float), np.nan)
    return f


def part_e(d):
    tr = M.features("467550"); tr = tr[tr.year <= 2021]
    f = hehuan_features()
    ev = d[d.hour.isin([20, 21])]
    x = f.reindex(ev.index)
    rows = [dict(model="露點差（規則的分數）", auc_within_month=M.within_month_auc(ev.ahi5, np.where(ev.no_rain3, ev.dpd, -99), ev.month),
                 auc=auc(ev.ahi5, np.where(ev.no_rain3, ev.dpd, -99)))]
    for name in M.MODELS:
        model, cols = M.make(name)
        model.fit(tr[cols], tr["y"])
        p = model.predict_proba(x[cols])[:, 1]
        rows.append(dict(model=name, auc_within_month=M.within_month_auc(ev.ahi5, p, ev.month), auc=auc(ev.ahi5, p),
                         mean_prob=float(np.mean(p)), ahi_clear=ev.ahi5.mean()))
    e = pd.DataFrame(rows); e.round(3).to_csv(T / "hehuan_ahi_models_vs_ahi.csv", index=False, encoding="utf-8-sig")
    print(f"\n=== E. Yushan-trained models at Hehuanshan 20/21 LST vs AHI ({len(ev)} hours)"); print(e.round(3).to_string())


if __name__ == "__main__":
    hh = frame("C0H9C0", "ahi_points_hehuan.csv.gz")
    ys = frame("467550", "ahi_points.csv.gz")
    print(f"Hehuanshan hours with rule and AHI: {len(hh)} ({hh.index.min():%Y-%m}..{hh.index.max():%Y-%m}); Yushan {len(ys)}")
    part_a(hh, ys); part_b(hh); part_c(hh); part_d(hh); part_e(hh)
