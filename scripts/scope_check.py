# -*- coding: utf-8 -*-
"""Checks after the second professor's interview. All criteria were fixed beforehand in docs/DECISIONS.md D18-D20.

A. Icing at Hehuanshan: hours with t <= 2 degC and zero wind for >= 3 h are dropped; every Hehuanshan number of the report
   before / after, plus the lower bound (icing hours counted as not clear) and other icing definitions.
B. Can dew-point depression tell whether the station is inside cloud? Manual visibility < 1 km or "sky obscured", 20/21 LST.
C. "Above the cloud belt" (>= 2500 m): fixed Yushan rule at Lulin, Kunyang, Hehuanshan against Himawari 2020-2022,
   and at Alishan, Anbu, Taipei against manual cloud.
D. Yushan humidity record: RH while it rains, by period and station; rule skill without the low-reading years.
E. Cloud below the station does not matter for stargazing: Yushan 2020-2021 with cloud tops < 4 km ignored, ERA5 low / total /
   mid+high cloud one at a time, and the humid-hour numbers of Hehuanshan next to Yushan for 2020-2022.
Outputs: results/tables/scope_*.csv (aggregated statistics only)
"""
import sys
import pathlib
import warnings

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V, clean   # noqa: E402
import himawari_check as H                              # noqa: E402
import hehuan_himawari as HH                            # noqa: E402
import bt_check as B                                    # noqa: E402

T = C.RESULTS / "tables"
DPD_T = 2.21
RNG = np.random.default_rng(20261208)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)


def save(df, name, index=False):
    df.round(3).to_csv(T / f"scope_{name}.csv", index=index, encoding="utf-8-sig")
    print(f"\n=== {name}"); print(df.round(3).to_string())


def hourly(stn):
    h = pd.read_csv(C.PROCESSED / "hourly" / f"{stn}_hourly.csv.gz", index_col="time", parse_dates=["time"], low_memory=False)
    return h[~h.index.duplicated()].sort_index()


def nights(stn):
    d = pd.read_csv(C.PROCESSED / "night_hours" / f"{stn}_night_hours.csv.gz", index_col="time", parse_dates=["time"], low_memory=False)
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d = d[d["dpd"].notna() & d["rain_3h_known"].astype(bool) & (d.index < "2026")].copy()
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["month"], d["hour"], d["year"] = d.index.month, d.index.hour, d.index.year
    return d


def block_ci(d, fn, key, n=500):
    """95% interval resampling whole blocks (key = array of block labels)."""
    g = pd.Series(np.arange(len(d))).groupby(np.asarray(key)).apply(np.array).tolist()
    v = [fn(d.iloc[np.concatenate([g[i] for i in RNG.integers(0, len(g), len(g))])]) for _ in range(n)]
    return np.nanpercentile(v, [2.5, 97.5])


# ---------------------------------------------------------------------------------------------------------------- A
def evening(d, cols):
    ev = d[d.hour.isin([20, 21])]
    ev = ev[ev.groupby("night")["rule"].transform("size") == 2]
    return ev.groupby("night").agg(month=("month", "first"), **{c: (c, "all") for c in cols})


def part_a():
    h = hourly("C0H9C0"); h = h[(h.index >= "2011-11") & (h.index < "2026")]   # no humidity before 2011-11
    defs = {"主要：≤ 2°C、零風 ≥ 3 小時": dict(), "≤ 0°C": dict(t_max=0.0), "零風 ≥ 1 小時": dict(min_run=1),
            "零風 ≥ 6 小時": dict(min_run=6), "加上相對濕度 ≥ 95%": dict(rh_min=95)}
    d = nights("C0H9C0")
    a = HH.frame("C0H9C0", "ahi_points_hehuan.csv.gz")
    bt = d[d.year.between(2020, 2024)].join(B.load_bt("C0H9C0")[["bt5"]], how="inner")
    ky = nights("C0H990"); ice_ky = clean.icing_mask(hourly("C0H990"))
    a["both"] = a.rule & a.ahi5; bt["both"] = bt.rule & bt.bt5

    def stats(drop, floor=None):
        f = lambda x: x[~drop.reindex(x.index).fillna(False).astype(bool)]
        dd, aa = f(d), f(a)
        kk = ky[~ice_ky.reindex(ky.index).fillna(False).astype(bool)] if drop.any() else ky
        j = dd[["rule"]].join(kk[["rule"]], how="inner", rsuffix="_k")
        win = aa[aa.season.str.startswith("冬")]; su = aa[aa.season.str.startswith("夏") & aa.rule]
        return dict(n_night_hours=len(dd), evening_clear=evening(dd, ["rule"]).rule.mean(), rh98=(aa.rh >= 98).mean(), n_ahi=len(aa),
                    rule_clear=aa.rule.mean(), ahi_clear=aa.ahi5.mean(), kappa_ahi=V.kappa(aa.rule, aa.ahi5),
                    auc_ahi=H.auc(aa.ahi5, np.where(aa.no_rain3, aa.dpd, -99)), winter_rule=win.rule.mean(), winter_ahi=win.ahi5.mean(),
                    winter_kappa=V.kappa(win.rule, win.ahi5), summer_ahi_when_rule=su.ahi5.mean(),
                    summer_high_when_rule=(su.frac_high5 >= 0.5).mean(), n_kunyang=len(j), kappa_kunyang=V.kappa(j.rule, j.rule_k))

    none = pd.Series(False, index=h.index)
    rows = [dict(version="未剔除", **stats(none))]
    for k, kw in defs.items():
        m = clean.icing_mask(h, **kw); rows.append(dict(version=k, **stats(m)))
    s = pd.DataFrame(rows).set_index("version").T
    save(s, "icing_hehuan_summary", index=True)
    ice = clean.icing_mask(h)
    print("icing hours", int((ice.reindex(h.index).fillna(False).astype(bool) & h.rh.notna()).sum()), "of", int(h.rh.notna().sum()), "; night hours", int(ice.reindex(d.index).sum()),
          "; by month", ice.groupby(ice.index.month).mean().round(3).to_dict())
    iced = a[ice.reindex(a.index).fillna(False).astype(bool)]
    print(f"iced hours with AHI: {len(iced)}, rule clear {iced.rule.mean():.3f}, AHI clear {iced.ahi5.mean():.3f}, RH>=95 {(iced.rh >= 95).mean():.3f}")
    # monthly: before / after / lower bound
    out = {}
    for tag, base, cols in (("rule", d, ["rule"]), ("rule_and_ahi", a, ["both"]), ("rule_and_bt", bt, ["both"])):
        m = ice.reindex(base.index).fillna(False).astype(bool)
        low = base.copy(); low.loc[m, cols[0]] = False; low["rule"] = low["rule"] & ~m
        for v, x in (("before", base), ("after", base[~m]), ("lower", low)):
            e = evening(x, list(dict.fromkeys(cols)))
            out[f"evening_{tag}_{v}"] = e.groupby("month")[cols[0]].mean()
            out[f"evening_{tag}_{v}_n"] = e.groupby("month").size()
            if tag != "rule":
                out[f"late_{tag}_{v}"] = x[x.hour.isin([0, 4])].groupby("month")[cols[0]].mean()
    save(pd.DataFrame(out).sort_index(axis=1), "icing_hehuan_monthly", index=True)


# ---------------------------------------------------------------------------------------------------------------- B
MANNED = (("467550", "玉山", 3845), ("467530", "阿里山", 2413), ("466910", "鞍部", 838), ("466920", "臺北", 6))


def manned(stn):
    d = V.prepare(nights(stn), (20, 21)); d = d[d.year <= 2021]
    o = d["sky_obscured"].astype(bool) if "sky_obscured" in d else False
    d["vis"] = d["vis_manual"]
    d = d[d.vis.notna() | o].copy()
    d["fog"] = (d.vis < 1) | d["sky_obscured"].astype(bool)
    return d


def part_b():
    rows, bins, kinds = [], [], []
    for stn, name, alt in MANNED:
        d = manned(stn)
        pred = pd.Series(False, index=d.index); ths = []
        for y in d.year.unique():
            tr = d[d.year != y]; t, _ = V.youden_threshold(tr.dpd, ~tr.fog, "ge"); ths.append(t)
            pred[d.index[d.year == y]] = d.dpd[d.year == y] < t
        for ss, g in [("全年", d)] + list(d.groupby(HH.season_of(d.month))):
            p = pred[g.index]; q = g.dpd < DPD_T
            m, f = V.metrics(g.fog, p), V.metrics(g.fog, q)
            r = dict(station=name, alt_m=alt, season=ss, n=len(g), fog_share=g.fog.mean(), auc=H.auc(g.fog, -g.dpd),
                     th_min=min(ths), th_max=max(ths), kappa=m["kappa"], precision=m["precision"], recall=m["recall"],
                     kappa_2p21=f["kappa"], precision_2p21=f["precision"], recall_2p21=f["recall"],
                     fog_among_notclear=g.fog[~g.y].mean(), clear_among_nofog=g.y[~g.fog].mean())
            if ss == "全年":
                r["kappa_lo"], r["kappa_hi"] = block_ci(pd.DataFrame(dict(f=g.fog, p=p)), lambda s: V.kappa(s.f, s.p), g.year)
            rows.append(r)
        # what is the sky like in the four cells of rule x truth
        k = d.assign(kind=np.select([d.y, d.fog], ["晴", "不晴：測站在雲霧裡"], "不晴：雲在測站以外"))
        x = k.groupby("kind").agg(n=("rule", "size"), rule_clear=("rule", "mean"), dpd_median=("dpd", "median"), rh_median=("rh", "median"))
        kinds.append(x.assign(station=name, share=x.n / len(k)).reset_index())
    save(pd.DataFrame(rows), "fog_from_dpd"); save(pd.concat(kinds), "fog_rule_by_sky")


# ---------------------------------------------------------------------------------------------------------------- C
def part_c():
    L = pd.read_csv(C.PROCESSED / "lulin" / "lulin_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    L["no_rain3"] = L["rain_3h_known"].astype(bool) & (L["rain_3h"] == 0)
    L = L[L.dpd.notna() & L.rain_3h_known.astype(bool)].copy(); L["rule"] = (L.dpd >= DPD_T) & L.no_rain3
    L["month"], L["hour"], L["year"] = L.index.month, L.index.hour, L.index.year
    sites = {}
    for stn, name, alt, f in (("467550", "玉山", 3845, "ahi_points.csv.gz"), ("lulin", "鹿林", 2862, "ahi_points.csv.gz"),
                              ("C0H990", "昆陽", 3076, "ahi_points_hehuan.csv.gz"), ("C0H9C0", "合歡山", 3402, "ahi_points_hehuan.csv.gz")):
        d = L if stn == "lulin" else nights(stn)
        if stn.startswith("C0"):
            d = d[~clean.icing_mask(hourly(stn)).reindex(d.index).fillna(False).astype(bool)]
        sites[name] = (alt, d.join(HH.load_ahi(f, stn)[["ahi5", "frac_high5"]], how="inner"))
    common = set.intersection(*[set(d.index[d.year.between(2020, 2022)]) for _, d in sites.values()])
    rows = []
    for per in ("2020–2022（主要）", "2020–2022 四站共同小時", "2020–2024"):
        for name, (alt, d) in sites.items():
            g0 = d[d.year.between(2020, 2022)] if "2022" in per else d[d.year <= 2024]
            if "共同" in per:
                g0 = g0[g0.index.isin(common)]
            for ss, g in [("全年", g0)] + list(g0.groupby(HH.season_of(g0.month))):
                s = pd.DataFrame(dict(a=g.ahi5, r=g.rule, x=np.where(g.no_rain3, g.dpd, -99)), index=g.index)
                r = dict(period=per, station=name, alt_m=alt, season=ss, n=len(g), rule_clear=g.rule.mean(), ref_clear=g.ahi5.mean(),
                         auc=H.auc(s.a, s.x), kappa=V.kappa(s.a, s.r))
                if ss == "全年" and "主要" in per:
                    r["auc_lo"], r["auc_hi"] = block_ci(s, lambda z: H.auc(z.a, z.x), s.index.to_period("W"))
                    r["kappa_lo"], r["kappa_hi"] = block_ci(s, lambda z: V.kappa(z.a, z.r), s.index.to_period("W"))
                rows.append(r)
    c = pd.DataFrame(rows)
    b = c[c.station == "玉山"].set_index(["period", "season"])[["auc", "kappa"]]
    c = c.join(b, on=["period", "season"], rsuffix="_yushan")
    c["pass1_auc"] = c.auc >= c.auc_yushan - 0.05; c["pass2_kappa"] = c.kappa >= c.kappa_yushan - 0.10
    c["pass3_share"] = (c.rule_clear - c.ref_clear).abs() <= 0.10
    save(c, "above_belt_vs_himawari")
    rows = []
    for stn, name, alt in MANNED:
        d = V.prepare(nights(stn), (20, 21)); d = d[d.year <= 2021]
        lo, hi = block_ci(d, lambda s: V.kappa(s.y, s.rule), d.year)
        import ml_check as M
        m = V.metrics(d.y, d.rule)
        rows.append(dict(station=name, alt_m=alt, n=len(d), observed_clear=d.y.mean(), rule_clear=d.rule.mean(), precision=m["precision"],
                         kappa=m["kappa"], kappa_lo=lo, kappa_hi=hi, auc_within_month=M.within_month_auc(d.y, np.where(d.no_rain3, d.dpd, -99), d.month)))
    save(pd.DataFrame(rows), "fixed_rule_vs_manual")


# ---------------------------------------------------------------------------------------------------------------- D
def part_d():
    per = {"2011–2021": ("2011-11", "2022-01"), "2022": ("2022", "2023"), "2023": ("2023", "2024"), "2024-01～06": ("2024", "2024-07"),
           "2024-07～11": ("2024-07", "2024-12"), "2024-12～2025-09": ("2024-12", "2025-10"), "2025-10～2026-08": ("2025-10", "2026-09")}
    hs = {n: hourly(s) for s, n in (("467550", "玉山"), ("467530", "阿里山"), ("C0H9C0", "合歡山"))}
    wet = None
    for h in hs.values():
        h = h.asfreq("h"); w = (h.precip >= 1) & (h.t_air > 0) & h.rh.notna()
        wet = w if wet is None else wet.reindex(w.index.union(wet.index), fill_value=False) & w.reindex(w.index.union(wet.index), fill_value=False)
    t = wet.index[wet]
    rows = []
    for k, (a, b) in per.items():
        i = t[(t >= a) & (t < b)]
        rows.append(dict(period=k, n=len(i), **{f"rh_median_{n}": h.rh.reindex(i).median() for n, h in hs.items()},
                         **{f"rh_ge95_{n}": (h.rh.reindex(i) >= 95).mean() for n, h in hs.items()}))
    save(pd.DataFrame(rows), "rh_while_raining")
    y = hs["玉山"]; r = y[(y.precip >= 1) & (y.precip.shift(1) > 0) & (y.t_air > 0) & y.rh.notna()]
    med = r.groupby(r.index.year).rh.median()
    d = V.prepare(nights("467550"), (20, 21)); d = d[d.year <= 2021]
    _, oof, th = V.loyo(d, ["R_dpd"]); d = d.loc[oof.index]; d["p"] = oof["R_dpd"].astype(bool)
    z = d.groupby("year").apply(lambda g: pd.Series(dict(n=len(g), kappa=V.kappa(g.y, g.p), rule_clear=g.p.mean(), observed_clear=g.y.mean())))
    z["rh_median_raining"] = med
    save(z, "yushan_rh_by_year", index=True)
    rows = [dict(sample="全部年份", years=d.year.nunique(), n=len(d), kappa=V.kappa(d.y, d.p))]
    for c in (95, 96, 97):
        keep = med.index[med > c]; g = d[d.year.isin(keep)]
        g = g[g.year <= 2021]; _, o, t2 = V.loyo(g, ["R_dpd"])
        rows.append(dict(sample=f"只留下雨時濕度中位數 > {c}% 的年份（重選門檻）", years=g.year.nunique(), n=len(o), kappa=V.kappa(o["y"], o["R_dpd"]),
                         threshold_all=V.youden_threshold(g.dpd, g.y, "ge")[0]))
    save(pd.DataFrame(rows), "yushan_rh_sensitivity")
    print("corr kappa vs raining RH median", z.kappa.corr(z.rh_median_raining))


# ---------------------------------------------------------------------------------------------------------------- E
def part_e():
    d = V.prepare(nights("467550"), (20, 21)); y = d[d.year <= 2021]
    d = d[d.year.between(2020, 2021)].join(HH.load_ahi("ahi_points.csv.gz", "467550"), how="inner")
    d["mh"] = (d.frac_mid5 + d.frac_high5) <= 0.2
    rows = [dict(source=n, n=len(d), **{k: V.metrics(d.y, p)[k] for k in ("pred_rate", "precision", "recall", "kappa")})
            for n, p in (("衛星 全部的雲", d.ahi5), ("衛星 忽略雲頂低於 4 km", d.mh), ("規則且衛星 全部的雲", d.rule & d.ahi5), ("規則且衛星 忽略雲頂低於 4 km", d.rule & d.mh))]
    x = d[~d.ahi5 & d.mh]; rows.append(dict(source="只有低雲的小時", n=len(x), pred_rate=x.rule.mean(), precision=x.y[x.rule].mean()))
    rows += [dict(source=f"ERA5 {c} 單獨的 AUC", n=len(y), auc=H.auc(y.y, -y[c])) for c in ("e_lcc", "e_tcc", "e_mh")]
    save(pd.DataFrame(rows), "ignore_low_cloud")
    rows = []
    for stn, f in (("C0H9C0", "ahi_points_hehuan.csv.gz"), ("467550", "ahi_points.csv.gz")):
        a = HH.frame(stn, f)
        if stn == "C0H9C0":
            a = a[~clean.icing_mask(hourly(stn)).reindex(a.index).fillna(False).astype(bool)]
        for per, g in (("2020-2022", a[a.index.year <= 2022]), ("2020-2024", a)):
            h = g[(g.rh >= 98) & g.no_rain3]
            rows.append(dict(stn=stn, period=per, n=len(g), rh98=(g.rh >= 98).mean(), n_humid=len(h), auc_cooling=H.auc(h.ahi5, -h.dt3),
                             rule=g.rule.mean(), ahi=g.ahi5.mean(), rule_and_ahi=(g.rule & g.ahi5).mean()))
    save(pd.DataFrame(rows), "humid_hours")


if __name__ == "__main__":
    for p in (sys.argv[1:] or list("ABCDE")):
        {"A": part_a, "B": part_b, "C": part_c, "D": part_d, "E": part_e}[p]()
