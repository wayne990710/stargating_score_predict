# -*- coding: utf-8 -*-
"""Week 10: checks suggested by the literature review, and the Lulin three-way comparison.

A. Moonlight sensitivity of the Yushan truth (manual night cloud at 20/21 LST, 2008-2021).
   Night observers may miss cloud on dark nights (Sun et al. 2000, appendix A). Durr & Philipona (2004) keep only
   observations with the moon higher than 10 deg and at least half illuminated. We split the truth hours by moon
   condition and compare the observed clear share and the skill of the dew-point-depression rule (out-of-fold).
B. "Moist but cloud-free" hours at Yushan: how often is the sky observed clear when the rule says not clear.
C. Lulin (2862 m): dew-point-depression rule vs Boltwood cloud sensor vs ERA5 mid+high cloud, same hours (20-04 LST),
   by season and half of the night, three sensor thresholds; plus checks of how (in)dependent the sensor is of humidity.

All inputs already exist in the repo / cache; nothing is fetched. 2026 is not used.
Outputs: results/tables/week10_*.csv
"""
import sys
import pathlib

import ephem
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from hehuan import config as C, validate as V, era5 as E   # noqa: E402

T = C.RESULTS / "tables"
RNG = np.random.default_rng(20261129)
DPD_BINS = [0, 0.5, 1, 2.21, 3, 5, 8, 12, 40]
DPD_LABELS = ["0–0.5", "0.5–1", "1–2.2", "2.2–3", "3–5", "5–8", "8–12", "12+"]


def auc(y, x):
    ok = pd.notna(x) & pd.notna(y)
    y = np.asarray(y[ok], bool)
    if y.sum() == 0 or (~y).sum() == 0:
        return np.nan
    return roc_auc_score(y, np.asarray(x[ok], float))


def year_block_ci(d, fn, n=1000):
    """95% interval of fn(sample) resampling whole years with replacement."""
    years = d["year"].unique()
    parts = {y: g for y, g in d.groupby("year")}
    vals = []
    for _ in range(n):
        s = pd.concat([parts[y] for y in RNG.choice(years, len(years))])
        vals.append(fn(s))
    return np.nanpercentile(vals, [2.5, 97.5])


# ----------------------------------------------------------------------------------------------------------- A
def moon_state(times, lat, lon, elev):
    """Moon altitude (deg) and illuminated fraction at local (UTC+8) timestamps."""
    obs = ephem.Observer()
    obs.lat, obs.lon, obs.elevation = str(lat), str(lon), elev
    obs.pressure = 0
    moon = ephem.Moon()
    alt, ill = [], []
    for t in times:
        obs.date = (t - pd.Timedelta(hours=8)).to_pydatetime()
        moon.compute(obs)
        alt.append(np.degrees(float(moon.alt)))
        ill.append(moon.phase / 100.0)
    return np.array(alt), np.array(ill)


def part_a_b():
    stn = C.station("467550")
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"], low_memory=False)
    d = V.prepare(nh, (20, 21))
    d = d[d.year <= 2021]
    _, oof, _ = V.loyo(d, ["R_dpd", "E_mh"])
    d = d.loc[oof.index].copy()
    d["rule"] = oof["R_dpd"].astype(bool)
    d["era5"] = oof["E_mh"].astype(bool)
    alt, ill = moon_state(d.index, stn.lat, stn.lon, stn.alt_m)
    d["moon_alt"], d["moon_ill"] = alt, ill
    d["moon"] = np.select([(alt > 10) & (ill >= 0.5), alt < 0], ["亮（月高 >10° 且照亮 ≥50%）", "暗（月亮在地平線下）"], "其他")

    # A1: skill and observed clear share by moon condition
    rows = []
    for key, g in [("全部", d)] + list(d.groupby("moon")):
        m = V.metrics(g["y"], g["rule"])
        lo, hi = year_block_ci(g, lambda s: V.kappa(s["y"], s["rule"]))
        rows.append(dict(moon=key, n=len(g), observed_clear=g["y"].mean(), rule_clear=g["rule"].mean(),
                         precision=m["precision"], recall=m["recall"], kappa=m["kappa"], kappa_lo=lo, kappa_hi=hi,
                         auc_dpd=auc(g["y"], g["dpd"]), kappa_era5_mh=V.kappa(g["y"], g["era5"]),
                         mean_cloud=g["cloud_manual_eff"].mean(), share_cloud0=(g["cloud_manual_eff"] == 0).mean()))
    a1 = pd.DataFrame(rows)
    a1.round(3).to_csv(T / "week10_moon_sensitivity.csv", index=False, encoding="utf-8-sig")
    bright, dark = d[d.moon.str.startswith("亮")], d[d.moon.str.startswith("暗")]
    both = pd.concat([bright.assign(b=1), dark.assign(b=0)])

    def diff(s):
        return s.loc[s.b == 0, "y"].mean() - s.loc[s.b == 1, "y"].mean()

    def kdiff(s):
        return V.kappa(s.loc[s.b == 0, "y"], s.loc[s.b == 0, "rule"]) - V.kappa(s.loc[s.b == 1, "y"], s.loc[s.b == 1, "rule"])

    extra = dict(dark_minus_bright_clear=diff(both), clear_ci=year_block_ci(both, diff).round(3).tolist(),
                 dark_minus_bright_kappa=kdiff(both), kappa_ci=year_block_ci(both, kdiff).round(3).tolist())

    # A2: observed clear share at the same dew-point depression, bright vs dark
    d["dpd_bin"] = pd.cut(d["dpd"], DPD_BINS, labels=DPD_LABELS, include_lowest=True)
    a2 = d[d.moon != "其他"].groupby(["dpd_bin", "moon"], observed=True)["y"].agg(["mean", "size"]).unstack("moon")
    a2.columns = [f"{c[1][:1]}_{'clear' if c[0] == 'mean' else 'n'}" for c in a2.columns]
    a2.round(3).to_csv(T / "week10_moon_clear_by_dpd.csv", encoding="utf-8-sig")
    w = a2["亮_n"] + a2["暗_n"]
    extra["dark_minus_bright_clear_same_dpd"] = float(((a2["暗_clear"] - a2["亮_clear"]) * w).sum() / w.sum())
    extra["rule_minus_observed_bright"] = float(bright["rule"].mean() - bright["y"].mean())
    extra["rule_minus_observed_dark"] = float(dark["rule"].mean() - dark["y"].mean())
    pd.Series({k: str(v) for k, v in extra.items()}).to_csv(T / "week10_moon_extra.csv", header=["value"], encoding="utf-8-sig")
    # A3: by month, to make sure the moon split is not a season split
    a3 = d[d.moon != "其他"].groupby(["month", "moon"])["y"].mean().unstack("moon").round(3)
    a3.to_csv(T / "week10_moon_clear_by_month.csv", encoding="utf-8-sig")

    # B: moist but clear
    n_clear = int(d["y"].sum())
    missed = d[d["y"] & ~d["rule"]]
    rain_or_unknown = ~missed["no_rain3"]
    b_rows = [dict(item="觀測為晴的小時數", value=n_clear),
              dict(item="其中規則判為不晴（漏判）", value=len(missed)),
              dict(item="漏判占觀測晴的比例", value=len(missed) / n_clear),
              dict(item="漏判中：因近 3 小時有雨或雨量未知", value=int(rain_or_unknown.sum())),
              dict(item="漏判中：因露點差低於門檻（潮濕但晴）", value=int((~rain_or_unknown).sum())),
              dict(item="潮濕但晴占觀測晴的比例", value=float((~rain_or_unknown).sum()) / n_clear)]
    moist = d[d["no_rain3"] & ~d["rule"] & d["dpd"].notna()]
    b_rows += [dict(item="無雨且露點差低於門檻的小時數", value=len(moist)),
               dict(item="其中觀測為晴的比例", value=moist["y"].mean()),
               dict(item="其中雲量為 0 的比例", value=(moist["cloud_manual_eff"] == 0).mean())]
    sat = d[d["no_rain3"] & (d["rh"] >= 98)]
    b_rows += [dict(item="無雨且相對濕度 ≥98% 的小時數", value=len(sat)),
               dict(item="其中觀測為晴的比例", value=sat["y"].mean()),
               dict(item="其中被記為天空遮蔽（霧）的比例", value=sat["sky_obscured"].astype(bool).mean())]
    pd.DataFrame(b_rows).round(4).to_csv(T / "week10_moist_but_clear.csv", index=False, encoding="utf-8-sig")
    b2 = d[d["no_rain3"]].groupby("dpd_bin", observed=True).agg(n=("y", "size"), observed_clear=("y", "mean"),
                                                                 mean_cloud=("cloud_manual_eff", "mean"),
                                                                 obscured=("sky_obscured", lambda s: s.astype(bool).mean()))
    b2["season_cool_clear"] = d[d["no_rain3"] & ~d["wet_season"]].groupby("dpd_bin", observed=True)["y"].mean()
    b2["season_warm_clear"] = d[d["no_rain3"] & d["wet_season"]].groupby("dpd_bin", observed=True)["y"].mean()
    b2.round(3).to_csv(T / "week10_yushan_clear_by_dpd_norain.csv", encoding="utf-8-sig")
    print("=== A. moon ===\n", a1.round(3).to_string(index=False), "\n", extra)
    print(a2.round(3).to_string(), "\n", a3.to_string())
    print("=== B. moist but clear ===\n", pd.DataFrame(b_rows).round(4).to_string(index=False), "\n", b2.round(3).to_string())
    return extra


# ----------------------------------------------------------------------------------------------------------- C
SKY_THRESHOLDS = [-15.0, -20.0, -25.0]
DPD_T = 2.21      # Yushan all-year threshold (results/validation_467550.md)
EMH_T = 0.27      # Yushan all-year ERA5 mid+high threshold


def season_of(m):
    return np.select([np.isin(m, [6, 7, 8, 9]), np.isin(m, [10, 11, 12, 1, 2, 3])], ["夏半年 6–9 月", "冬半年 10–3 月"], "4–5 月")


def part_c():
    L = pd.read_csv(C.PROCESSED / "lulin" / "lulin_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    L = L[L.index.hour.isin(C.NIGHT_HOURS)].copy()
    L["year"], L["month"], L["hour"] = L.index.year, L.index.month, L.index.hour
    L["season"] = season_of(L["month"])
    L["half"] = np.where(L["hour"] >= 20, "前半夜 20–23 時", "後半夜 00–04 時")
    L["no_rain3"] = L["rain_3h_known"].astype(bool) & (L["rain_3h"] == 0)
    L["rule"] = (L["dpd"] >= DPD_T) & L["no_rain3"]
    L["wet_any"] = L["wet_any"].astype(bool)
    for t in SKY_THRESHOLDS:
        L[f"cs{int(-t)}"] = (L["sky_med"] <= t) & ~L["wet_any"]
    # Lulin (120.874E) sits on the border of two ERA5 cells: 120.75 (the Alishan file) is nearest, 121.0 is the Yushan file
    for tag, stn in (("a", "467530"), ("y", "467550")):
        e = E.load(stn)[["e_mh", "e_mcc", "e_hcc", "e_lcc", "e_tcc"]].add_suffix(f"_{tag}")
        L = L.join(e, how="left")
    L["era5"] = L["e_mh_a"] <= EMH_T
    L["era5_y"] = L["e_mh_y"] <= EMH_T
    L = L[L["dpd"].notna() & L["rain_3h_known"].astype(bool) & L["e_mh_a"].notna()]
    main = L[L.year != 2017]
    print(f"=== C. Lulin: {len(L)} common hours, {L.index.normalize().nunique()} dates; main sample (no 2017) {len(main)} ===")

    def block(g, cs):
        return dict(n=len(g), sensor_clear=g[cs].mean(), rule_clear=g["rule"].mean(), era5_clear=g["era5"].mean(),
                    agree_rule=(g[cs] == g["rule"]).mean(), kappa_rule=V.kappa(g[cs], g["rule"]),
                    kappa_era5=V.kappa(g[cs], g["era5"]), kappa_era5_ycell=V.kappa(g[cs], g["era5_y"]),
                    auc_dpd=auc(g[cs], g["dpd"]), auc_era5_mh=auc(g[cs], -g["e_mh_a"]),
                    precision_rule=V.metrics(g[cs], g["rule"])["precision"], recall_rule=V.metrics(g[cs], g["rule"])["recall"])

    rows = []
    for t in SKY_THRESHOLDS:
        cs = f"cs{int(-t)}"
        rows.append(dict(sky_threshold=t, season="全年", half="整夜", **block(main, cs)))
        for (s, h), g in main.groupby(["season", "half"]):
            rows.append(dict(sky_threshold=t, season=s, half=h, **block(g, cs)))
    c1 = pd.DataFrame(rows)
    # year-block interval for the main threshold
    ci = []
    for _, r in c1[c1.sky_threshold == -20].iterrows():
        g = main if r.season == "全年" else main[(main.season == r.season) & (main.half == r.half)]
        lo, hi = year_block_ci(g, lambda s: V.kappa(s["cs20"], s["rule"]), 500)
        ci.append((lo, hi))
    c1.loc[c1.sky_threshold == -20, ["kappa_rule_lo", "kappa_rule_hi"]] = np.array(ci)
    c1.round(3).to_csv(T / "week10_lulin_three_way.csv", index=False, encoding="utf-8-sig")
    print(c1[c1.sky_threshold == -20].round(3).to_string(index=False))
    print(c1[c1.sky_threshold != -20][["sky_threshold", "season", "half", "sensor_clear", "kappa_rule", "kappa_era5", "auc_dpd"]].round(3).to_string(index=False))

    # month x hour clear share on the SAME hours, for the three sources
    mh = []
    for name, col in (("感測器", "cs20"), ("規則", "rule"), ("ERA5 中高雲", "era5")):
        t_ = main.groupby(["month", "hour"])[col].mean().unstack("hour")[C.NIGHT_HOURS].round(3)
        t_.insert(0, "source", name)
        mh.append(t_)
    mh = pd.concat(mh)
    mh.to_csv(T / "week10_lulin_month_hour_three_sources.csv", encoding="utf-8-sig")
    print(mh[mh.index.isin([1, 6, 7, 8])].to_string())
    n_mh = main.groupby(["month", "hour"]).size().unstack("hour")[C.NIGHT_HOURS]
    print("min cell n:", int(n_mh.min().min()))

    # 2017 separately (possible 1 h clock offset in the cloud sensor)
    y17 = L[L.year == 2017]
    r17 = dict(year=2017, **block(y17, "cs20")) if len(y17) > 100 else {}
    by_year = pd.DataFrame([dict(year=y, **block(g, "cs20")) for y, g in L.groupby("year")])
    by_year.round(3).to_csv(T / "week10_lulin_by_year.csv", index=False, encoding="utf-8-sig")
    print(by_year[["year", "n", "sensor_clear", "rule_clear", "era5_clear", "kappa_rule", "kappa_era5", "auc_dpd"]].round(3).to_string(index=False))

    # ---- how independent is the sensor of humidity?
    # (1) share of hours the sensor calls clear, by dew-point depression (dry hours only: no rain)
    main = main.copy()
    main["dpd_bin"] = pd.cut(main["dpd"], DPD_BINS, labels=DPD_LABELS, include_lowest=True)
    d1 = main[main["no_rain3"]].groupby("dpd_bin", observed=True).agg(
        n=("cs20", "size"), sensor_clear=("cs20", "mean"), wet_flag=("wet_any", "mean"),
        sky_cold_but_wet=("sky_med", lambda s: np.nan), sky_median=("sky_med", "median"))
    cold = main[main["no_rain3"] & (main["sky_med"] <= -20)]
    d1["sky_cold_but_wet"] = cold.groupby("dpd_bin", observed=True)["wet_any"].mean()
    d1.round(3).to_csv(T / "week10_lulin_sensor_by_dpd.csv", encoding="utf-8-sig")
    print(d1.round(3).to_string())
    # (2) inside the clear mode (sky <= -25, not wet): does the sky-minus-ambient reading follow surface humidity?
    cl = main[(main["sky_med"] <= -25) & ~main["wet_any"]].copy()
    for c in ("sky_med", "td_magnus", "t_air", "dpd", "rh"):
        cl[c + "_dm"] = cl[c] - cl.groupby("year")[c].transform("mean")     # remove year-to-year sensor changes
    slope_td = np.polyfit(cl["td_magnus_dm"], cl["sky_med_dm"], 1)[0]
    slope_dpd = np.polyfit(cl["dpd_dm"], cl["sky_med_dm"], 1)[0]
    d2 = dict(n_clear_mode=len(cl), r_sky_vs_dewpoint=cl["sky_med_dm"].corr(cl["td_magnus_dm"]),
              r_sky_vs_tair=cl["sky_med_dm"].corr(cl["t_air_dm"]), r_sky_vs_dpd=cl["sky_med_dm"].corr(cl["dpd_dm"]),
              slope_sky_per_degC_dewpoint=slope_td, slope_sky_per_degC_dpd=slope_dpd,
              sky_median_dpd_lt5=cl.loc[cl.dpd < 5, "sky_med"].median(), sky_median_dpd_ge12=cl.loc[cl.dpd >= 12, "sky_med"].median())
    # (3) how much of the agreement comes from the wet flag
    nowet = (main["sky_med"] <= -20)
    d2.update(kappa_rule_with_wet_flag=V.kappa(main["cs20"], main["rule"]), kappa_rule_without_wet_flag=V.kappa(nowet, main["rule"]),
              share_hours_wet=main["wet_any"].mean(), share_wet_with_rain=main.loc[main.wet_any, "no_rain3"].rsub(1).mean(),
              sensor_not_clear_only_by_wet=((main["sky_med"] <= -20) & main["wet_any"]).mean())
    t_own, j_own = V.youden_threshold(main.loc[main["no_rain3"], "dpd"], main.loc[main["no_rain3"], "cs20"], "ge")
    own = (main["dpd"] >= t_own) & main["no_rain3"]
    d2.update(lulin_own_dpd_threshold=t_own, kappa_rule_own_threshold=V.kappa(main["cs20"], own), rule_clear_own_threshold=own.mean())
    # (4) hours where rule and sensor disagree: what does ERA5 say
    dis1 = main[main["rule"] & ~main["cs20"]]
    dis2 = main[~main["rule"] & main["cs20"]]
    d2.update(n_rule_clear_sensor_not=len(dis1), era5_clear_when_rule_clear_sensor_not=dis1["era5"].mean(),
              sky_median_rule_clear_sensor_not=dis1["sky_med"].median(), wet_share_rule_clear_sensor_not=dis1["wet_any"].mean(),
              n_sensor_clear_rule_not=len(dis2), era5_clear_when_sensor_clear_rule_not=dis2["era5"].mean(),
              dpd_median_sensor_clear_rule_not=dis2["dpd"].median(), rain_share_sensor_clear_rule_not=(~dis2["no_rain3"]).mean())
    pd.Series(d2).round(4).to_csv(T / "week10_lulin_independence.csv", header=["value"], encoding="utf-8-sig")
    print(pd.Series(d2).round(3).to_string())
    # (5) summer late night: ERA5 mid+high cloud when BOTH ground sources say clear
    sm = main[(main.season == "夏半年 6–9 月")]
    c5 = sm.groupby("half")[list(sm.columns)].apply(lambda g: pd.Series(dict(
        n=len(g), both_clear=(g["rule"] & g["cs20"]).mean(),
        era5_mh_median_when_both_clear=g.loc[g["rule"] & g["cs20"], "e_mh_a"].median(),
        era5_hcc_median_when_both_clear=g.loc[g["rule"] & g["cs20"], "e_hcc_a"].median(),
        era5_mcc_median_when_both_clear=g.loc[g["rule"] & g["cs20"], "e_mcc_a"].median(),
        era5_clear_when_both_clear=g.loc[g["rule"] & g["cs20"], "era5"].mean(),
        era5_mh_median_all=g["e_mh_a"].median())))
    c5.round(3).to_csv(T / "week10_lulin_summer_era5_when_both_clear.csv", encoding="utf-8-sig")
    print(c5.round(3).to_string())


if __name__ == "__main__":
    part_a_b()
    part_c()
