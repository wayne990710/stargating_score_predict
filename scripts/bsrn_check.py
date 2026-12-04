# -*- coding: utf-8 -*-
"""Yushan long-wave downward radiation (BSRN station YUS) as a second, instrument-based night-sky reference.

Why   : a third professor (interview 2026-12-04) advised comparing the Yushan long-wave radiation with the manual
        night cloud. Manual night cloud exists only at 20 and 21 LST and stops after 2021; the pyrgeometer runs all
        night and continues to 2025, so it can check the rule and Himawari late at night and after 2021.
Method (fixed before looking at the results, same form as APCADA, Dürr & Philipona, 2004):
  apparent emittance      eps = LWD / (sigma * T^4)
  cloud-free emittance    eps_clear = 0.23 + k * (e / T)^(1/7)          (e in Pa, T in K)
  score                   k_obs = (eps - 0.23) / (e / T)^(1/7)          (the k that this observation implies)
  long-wave clear         k_obs <= k_t   (equivalent to the cloud-free index CFI <= 1 with a site-calibrated k)
  APCADA calibrates k at each station; here k_t is the Youden J cut against the manual cloud (clear = cloud <= 2/10),
  chosen leave-one-year-out. T, RH and LWD are the 30-minute means ending at each hour (scripts/fetch_bsrn_yushan.py).
Added after the first run (not planned beforehand, reported as such):
  - The T and RH in the BSRN file turned out to be the weather-station sensors (identical values from 2020 on), and the
    station RH is visibly faulty in 2023-2025 (see QC below). k_obs contains RH, so it inherits the fault. The plain
    emittance eps (LWD and T only) is therefore used as the reference in part B: it does not depend on the humidity
    sensor that the rule uses. Part A lists both scores; eps also happens to separate better (higher AUC).
  - Humidity-sensor QC: a month is flagged when the 95th percentile of its night-hour RH is below 90 % (the sensor
    cannot reach fog values, so dpd >= 2.21 is almost always true) or the 10th percentile is above 90 % (stuck wet).
    In 2008-2021 this flags 4 of 168 months. The rule is compared with long-wave only on unflagged months.
A. 20/21 LST, 2018-2021, against the manual cloud: long-wave test, the rule, both; AUC of the scores; by season;
   what the hours look like that the observer calls not clear but long-wave calls clear (ERA5 and Himawari high cloud).
B. Long-wave emittance as the reference, all night hours 2018-2025: rule vs long-wave by part of night and season,
   by year (with the flagged share), the flagged months themselves; Himawari cloud product and our BT tests vs
   long-wave at 20, 21, 00, 04 LST (2020-2024).
C. Recheck of the earlier comparison with the post-2025-06 satellite cloud column (docs/week05, sat2025_vs_rule):
   the same comparison split by period, because the humidity sensor was faulty until 2025-09.
Limit : a pyrgeometer barely sees thin, cold cirrus (APCADA explicitly leaves high cloud out), so "long-wave clear"
        means "no low or middle cloud and no fog", not "no cloud at all".
Only aggregated statistics are written to results/tables/bsrn_longwave_*.csv.
"""
import os
import sys
import pathlib

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V   # noqa: E402
import himawari_check as H                     # noqa: E402
import bt_check as B                           # noqa: E402

T = C.RESULTS / "tables"
BSRN = pathlib.Path(os.environ.get("LOCALAPPDATA", ".")) / "hehuan_cache" / "bsrn_yus" / "yus_hourly.csv.gz"
SIGMA, EPS_AD, DPD_T, CUT = 5.670374e-8, 0.23, 2.21, 0.2
pd.set_option("display.width", 250)


def k_obs(lwd, t_c, rh):
    tk = t_c + 273.15
    e = rh / 100 * 611.2 * np.exp(17.62 * t_c / (243.12 + t_c))      # Pa (Magnus, over water)
    eps = lwd / (SIGMA * tk ** 4)
    return eps, (eps - EPS_AD) / (e / tk) ** (1 / 7)


def frame():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"],
                     low_memory=False)
    q = nh.groupby([nh.index.year, nh.index.month]).rh.agg(n="count", rh_p10=lambda x: x.quantile(.1), rh_p95=lambda x: x.quantile(.95))
    q["rh_ok"] = (q.rh_p95 >= 90) & (q.rh_p10 <= 90) & (q.n >= 100)
    q.index.names = ["year", "month"]
    print("humidity QC, months flagged 2008-2021:", int((~q.rh_ok & (q.n >= 100))[q.index.get_level_values(0) <= 2021].sum()),
          "| 2022 onwards:", int((~q.rh_ok & (q.n >= 100))[q.index.get_level_values(0) >= 2022].sum()))
    b = pd.read_csv(BSRN, index_col="time", parse_dates=["time"])
    d = nh.join(b[["lwd", "lwd_sd", "t2", "rh"]].rename(columns={"rh": "rh_b"}), how="inner").dropna(subset=["lwd"])
    d = d[d.index.year <= 2025]
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d["rule"] = ((d["dpd"] >= DPD_T) & d["no_rain3"]).astype(float)
    d.loc[d["dpd"].isna() | ~d["rain_3h_known"].astype(bool), "rule"] = np.nan
    # T and RH: BSRN mast when present, otherwise the station value of the same hour
    d["t_use"] = d["t2"].fillna(d["t_air"]); d["rh_use"] = d["rh_b"].where(d["rh_b"].between(1, 100)).fillna(d["rh"])
    d["eps"], d["k"] = k_obs(d["lwd"], d["t_use"], d["rh_use"].clip(lower=1))
    d["year"] = d.index.year; d["month"] = d.index.month; d["hour"] = d.index.hour
    d["season"] = H.season_of(d.month)
    d = d.join(q[["rh_p10", "rh_p95", "rh_ok"]], on=["year", "month"])
    return d.dropna(subset=["k"])


def block_ci(d, truth, pred, n=500):
    """95 % interval of kappa, resampling whole nights (same idea as himawari_check.day_block_ci, on arrays)."""
    y = d[truth].to_numpy(bool); p = d[pred].to_numpy(bool)
    code = pd.factorize(d.index.normalize())[0]
    order = np.argsort(code, kind="stable"); bounds = np.searchsorted(code[order], np.arange(code.max() + 2))
    rng = np.random.default_rng(20261204); vals = []
    for _ in range(n):
        pick = rng.integers(0, code.max() + 1, code.max() + 1)
        idx = np.concatenate([order[bounds[k]:bounds[k + 1]] for k in pick])
        vals.append(V.kappa(pd.Series(y[idx]), pd.Series(p[idx])))
    return np.nanpercentile(vals, [2.5, 97.5])


def kb(g, truth, pred):
    g = g.dropna(subset=[truth, pred])
    return H.kblock(g, truth, pred) if len(g) > 30 else dict(n=len(g))


def part_a(d):
    a = d[d.hour.isin([20, 21])].dropna(subset=["cloud_manual_eff", "rule"]).copy()
    a["y"] = a["cloud_manual_eff"] <= 2
    a["rule"] = a["rule"].astype(bool)
    print(f"=== A. Yushan 20/21 LST with manual cloud and long-wave: {len(a)} hours, "
          f"{a.index.min():%Y-%m} .. {a.index.max():%Y-%m}; truth clear {a.y.mean():.3f}")
    folds = []
    a["lw_k"] = False; a["lw"] = False
    for yr, te in a.groupby("year"):
        tr = a[a.year != yr]
        t, j = V.youden_threshold(tr["k"], tr["y"], "le"); a.loc[te.index, "lw_k"] = te["k"] <= t
        t2, j2 = V.youden_threshold(tr["eps"], tr["y"], "le"); a.loc[te.index, "lw"] = te["eps"] <= t2
        folds.append(dict(test_year=yr, n=len(te), k_t=t, k_youden_j=j, eps_t=t2, eps_youden_j=j2))
    k_all, j_all = V.youden_threshold(a["k"], a["y"], "le"); e_all, je_all = V.youden_threshold(a["eps"], a["y"], "le")
    folds.append(dict(test_year="all", n=len(a), k_t=k_all, k_youden_j=j_all, eps_t=e_all, eps_youden_j=je_all))
    f = pd.DataFrame(folds); f.round(4).to_csv(T / "bsrn_longwave_thresholds.csv", index=False, encoding="utf-8-sig")
    print(f.round(4).to_string())
    a["lw_and_rule"] = a["lw"] & a["rule"]; a["lw_or_rule"] = a["lw"] | a["rule"]
    a["era5"] = a["e_mh"] <= H.EMH_T
    rows = []
    for name, col in (("長波輻射 發射率（留一年門檻）", "lw"), ("長波輻射 APCADA 形式（事前訂定）", "lw_k"), ("露點差判定規則", "rule"), ("長波且規則皆晴", "lw_and_rule"),
                      ("長波或規則任一晴", "lw_or_rule"), ("ERA5 中雲與高雲", "era5")):
        lo, hi = block_ci(a, "y", col)
        rows.append(dict(source=name, **H.kblock(a, "y", col), kappa_lo=lo, kappa_hi=hi))
    r = pd.DataFrame(rows)
    r["auc"] = [H.auc(a.y, -a.eps), H.auc(a.y, -a.k), H.auc(a.y, np.where(a.no_rain3, a.dpd, -99)), np.nan, np.nan, H.auc(a.y, -a.e_mh)]
    r.round(3).to_csv(T / "bsrn_longwave_yushan_truth.csv", index=False, encoding="utf-8-sig")
    print(r.round(3).to_string())
    print("AUC of other long-wave scores: LWD sd within 30 min",
          round(H.auc(a.y, -a.lwd_sd), 3), "| raw LWD", round(H.auc(a.y, -a.lwd), 3))
    print("rule vs long-wave on the same hours: kappa", round(V.kappa(a.lw, a.rule), 3))
    by = []
    for s, g in a.groupby("season"):
        by += [dict(season=s, source=n, **H.kblock(g, "y", c)) for n, c in
               (("長波輻射", "lw"), ("規則", "rule"), ("長波且規則", "lw_and_rule"))]
    pd.DataFrame(by).round(3).to_csv(T / "bsrn_longwave_yushan_truth_by_season.csv", index=False, encoding="utf-8-sig")
    print(pd.DataFrame(by).round(3).to_string())
    # the misses: observer says not clear, long-wave says clear. Is it high cloud?
    a["grp"] = np.select([a.y & a.lw, ~a.y & a.lw, a.y & ~a.lw], ["觀測晴、長波晴", "觀測不晴、長波晴", "觀測晴、長波不晴"], "觀測不晴、長波不晴")
    m = a.groupby("grp").agg(n=("y", "size"), manual_cloud=("cloud_manual_eff", "mean"), era5_low=("e_lcc", "mean"),
                             era5_mid=("e_mcc", "mean"), era5_high=("e_hcc", "mean"), rh=("rh", "mean"), dpd=("dpd", "mean"),
                             rule_clear=("rule", "mean"))
    ahi = H.load_ahi("467550")
    hc = [c for c in ahi.columns if "high" in c]
    if hc:
        j = a.join(ahi[hc + ["cloudy5"]], how="inner")
        m = m.join(j.groupby("grp").agg(n_ahi=("y", "size"), ahi_cloudy5=("cloudy5", "mean"), **{f"ahi_{c}": (c, "mean") for c in hc}))
    m.round(3).to_csv(T / "bsrn_longwave_miss_profile.csv", encoding="utf-8-sig")
    print(m.round(3).to_string())
    return e_all


def part_b(d, k_t):
    d = d.copy()
    d["lw"] = d["eps"] <= k_t
    d["part"] = np.select([d.hour.isin([20, 21]), d.hour.isin([22, 23, 0, 1])], ["20–21 時", "22–01 時"], "02–05 時")
    print(f"\n=== B. long-wave as reference (emittance <= {k_t:.4f}), all night hours: {len(d)} hours, "
          f"{d.index.min():%Y-%m} .. {d.index.max():%Y-%m}")
    r0 = d.dropna(subset=["rule"]).copy(); r0["rule"] = r0["rule"].astype(bool)
    r = r0[r0.rh_ok]
    print("rule vs long-wave on unflagged months:", len(r), "of", len(r0), "hours")
    rows = []
    for (s, p), g in r.groupby(["season", "part"]):
        rows.append(dict(season=s, part=p, **kb(g, "lw", "rule")))
    for p, g in r.groupby("part"):
        rows.append(dict(season="全年", part=p, **kb(g, "lw", "rule")))
    rows.append(dict(season="全年", part="整夜", **kb(r, "lw", "rule")))
    x = pd.DataFrame(rows).rename(columns={"truth_clear": "lw_clear", "pred_clear": "rule_clear"})
    x.round(3).to_csv(T / "bsrn_longwave_vs_rule.csv", index=False, encoding="utf-8-sig"); print(x.round(3).to_string())
    yr = pd.DataFrame([dict(year=y, flagged_share=float((~g.rh_ok).mean()), **kb(g, "lw", "rule"),
                            kappa_unflagged=kb(g[g.rh_ok], "lw", "rule").get("kappa", np.nan)) for y, g in r0.groupby("year")]).rename(
        columns={"truth_clear": "lw_clear", "pred_clear": "rule_clear"})
    yr.round(3).to_csv(T / "bsrn_longwave_vs_rule_by_year.csv", index=False, encoding="utf-8-sig"); print(yr.round(3).to_string())
    fm = r0[~r0.rh_ok].groupby(["year", "month"]).agg(n=("lw", "size"), rh_p10=("rh_p10", "first"), rh_p95=("rh_p95", "first"),
                                                     lw_clear=("lw", "mean"), rule_clear=("rule", "mean")).reset_index()
    fm.round(3).to_csv(T / "bsrn_longwave_humidity_sensor_months.csv", index=False, encoding="utf-8-sig"); print(fm.round(3).to_string())
    # Himawari: product and BT at 20, 21, 00, 04
    s = d.join(H.load_ahi("467550")[["ahi5"]], how="left").join(B.load_bt("467550")[["bt5", "thin5", "cold5"]], how="left")
    s = s[(s.year >= 2020) & (s.year <= 2024) & s.hour.isin([20, 21, 0, 4])]
    s.loc[~s.rh_ok, "rule"] = np.nan
    s["hh"] = np.where(s.hour.isin([20, 21]), "20–21 時", np.where(s.hour == 0, "00 時", "04 時"))
    rows = []
    for name, col in (("Himawari 雲產品", "ahi5"), ("Himawari 亮度溫度判雲", "bt5"), ("露點差判定規則", "rule")):
        g0 = s.dropna(subset=[col]).copy(); g0[col] = g0[col].astype(bool)
        rows.append(dict(source=name, season="全年", hh="全部", **kb(g0, "lw", col)))
        for (se, hh), g in g0.groupby(["season", "hh"]):
            rows.append(dict(source=name, season=se, hh=hh, **kb(g, "lw", col)))
    x = pd.DataFrame(rows).rename(columns={"truth_clear": "lw_clear", "pred_clear": "source_clear"})
    x.round(3).to_csv(T / "bsrn_longwave_vs_himawari.csv", index=False, encoding="utf-8-sig"); print(x.round(3).to_string())
    # where long-wave says clear but the BT tests say cloudy: how much of it is thin cirrus only
    g = s.dropna(subset=["bt5"]); g = g[g.lw]
    t = g.groupby(["season", "hh"]).apply(lambda q: pd.Series(dict(
        n=len(q), bt_cloudy=float((~q.bt5.astype(bool)).mean()),
        thin_only=float(((q.thin5 > CUT) & (q.cold5 <= CUT)).mean()))), include_groups=False).reset_index()
    t.round(3).to_csv(T / "bsrn_longwave_clear_what_bt_sees.csv", index=False, encoding="utf-8-sig"); print(t.round(3).to_string())


def part_c():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"],
                     low_memory=False)
    d = nh[nh.index >= "2025-06-01"].dropna(subset=["cloud_sat", "dpd"]).copy()
    d = d[d["rain_3h_known"].astype(bool)]
    d["rule"] = (d["dpd"] >= DPD_T) & (d["rain_3h"] == 0); d["sat"] = d["cloud_sat"] <= 2
    m, y = d.index.month, d.index.year
    parts = (("2025 年 6–9 月（濕度計異常）", (y == 2025) & np.isin(m, [6, 7, 8, 9])),
             ("2025 年 10 月–2026 年 3 月", (d.index >= "2025-10-01") & (d.index < "2026-04-01")),
             ("2026 年 6–8 月", (y == 2026) & np.isin(m, [6, 7, 8])),
             ("2025 年 10 月起全部", d.index >= "2025-10-01"))
    rows = []
    for name, sel in parts:
        g = d[sel]
        for half, gg in (("20–23 時", g[g.index.hour >= 20]), ("00–04 時", g[g.index.hour <= 4]), ("整夜", g)):
            rows.append(dict(period=name, part=half, n=len(gg), rh_p95=gg.rh.quantile(.95), sat_clear=gg.sat.mean(),
                             rule_clear=gg.rule.mean(), kappa=V.kappa(gg.sat, gg.rule)))
    x = pd.DataFrame(rows); x.round(3).to_csv(T / "sat2025_vs_rule_by_period.csv", index=False, encoding="utf-8-sig")
    print()
    print("=== C. post-2025-06 satellite cloud column vs rule, by period"); print(x.round(3).to_string())


if __name__ == "__main__":
    d = frame()
    print("hours with long-wave, T and RH:", len(d), "| BSRN T used", int(d.t2.notna().sum()), "| station T used", int(d.t2.isna().sum()))
    print(d.groupby("year").size().to_string())
    k_all = part_a(d)
    part_b(d, k_all)
    part_c()
