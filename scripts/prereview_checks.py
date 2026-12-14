# -*- coding: utf-8 -*-
"""Supplementary analyses after a pre-review (docs/DECISIONS.md D26, criteria fixed before computing).
A  Yushan 20/21 LST against manual cloud: rule, satellite, both clear, either clear (BT tests from 2015-07; product 2020-2021).
A2 Hehuanshan monthly: satellite only vs both clear.
B  Hehuanshan: rule-only evening clear share 2020-2024 vs the whole record; both-clear monthly share with year-block intervals.
C  Below 0 C: rule by air-temperature group, and a frost-point version.
D  Bright-moon subset of the main kappa values.
E  Lulin minus Yushan (AUC, kappa) with day-block intervals.
Outputs: results/tables/prereview_*.csv
usage: python scripts/prereview_checks.py [A] [B] [C] [D] [E]
"""
import sys
import pathlib

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, validate as V   # noqa: E402
import himawari_check as H                     # noqa: E402
import bt_check as B                           # noqa: E402
import scope_check as S                        # noqa: E402

T = C.RESULTS / "tables"; DPD_T = 2.21
RNG = np.random.default_rng(20261211)
pd.set_option("display.width", 250)


def save(df, name, index=False):
    df.round(3).to_csv(T / f"prereview_{name}.csv", index=index, encoding="utf-8-sig"); print(f"\n=== {name}"); print(df.round(3).to_string())


def ci(d, fn, key, n=1000):
    g = pd.Series(np.arange(len(d))).groupby(np.asarray(key)).apply(np.array).tolist()
    v = [fn(d.iloc[np.concatenate([g[i] for i in RNG.integers(0, len(g), len(g))])]) for _ in range(n)]
    lo, hi = np.nanpercentile(v, [2.5, 97.5]); return float(lo), float(hi)


def yushan():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "467550_night_hours.csv.gz", index_col="time", parse_dates=["time"], low_memory=False)
    d = V.prepare(nh, (20, 21)); d = d[d.year <= 2021].copy()
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    return d[d.dpd.notna() & d.rain_3h_known.astype(bool)]


# ---------------------------------------------------------------------------------------------------------------- A
def part_a():
    y = yushan()
    bt = B.load_bt("467550")[["bt5"]]
    prod = H.load_ahi("467550")[["ahi5"]]
    rows = []
    for label, d, sat in (("亮度溫度判雲 2015-07 到 2021", y.join(bt, how="inner"), "bt5"),
                          ("亮度溫度判雲 2015-07 到 2019（新資料）", y[y.year <= 2019].join(bt, how="inner"), "bt5"),
                          ("亮度溫度判雲 2020 到 2021", y[y.year >= 2020].join(bt, how="inner"), "bt5"),
                          ("雲產品 2020 到 2021", y[y.year >= 2020].join(prod, how="inner"), "ahi5")):
        if len(d) < 100:
            print("skip", label, len(d)); continue
        d = d.copy(); d["sat"] = d[sat].astype(bool); d["both"] = d.rule & d.sat; d["either"] = d.rule | d.sat
        day = d.index.normalize()
        for season, g in [("全年", d)] + list(d.groupby(H.season_of(d.month))):
            gd = g.index.normalize()
            for name, col in (("規則", "rule"), ("衛星", "sat"), ("兩者都判晴", "both"), ("任一判晴", "either")):
                lo, hi = ci(g, lambda s, c=col: V.kappa(s.y, s[c]), gd, 500)
                rows.append(dict(data=label, season=season, method=name, n=len(g), obs_clear=g.y.mean(), pred_clear=g[col].mean(),
                                 bias=g[col].mean() - g.y.mean(), kappa=V.kappa(g.y, g[col]), kappa_lo=lo, kappa_hi=hi))
            best = "rule" if V.kappa(g.y, g.rule) >= V.kappa(g.y, g.sat) else "sat"
            f = lambda s: V.kappa(s.y, s.both) - max(V.kappa(s.y, s.rule), V.kappa(s.y, s.sat))
            lo, hi = ci(g, f, gd, 1000)
            rows.append(dict(data=label, season=season, method="兩者都判晴 減 較高者", n=len(g), kappa=f(g), kappa_lo=lo, kappa_hi=hi))
            f2 = lambda s: V.kappa(s.y, s.both) - V.kappa(s.y, s.sat)
            lo, hi = ci(g, f2, gd, 1000)
            rows.append(dict(data=label, season=season, method="兩者都判晴 減 衛星", n=len(g), kappa=f2(g), kappa_lo=lo, kappa_hi=hi))
    save(pd.DataFrame(rows), "A_yushan_rule_sat_both")


def hehuan():
    nh = pd.read_csv(C.PROCESSED / "night_hours" / "C0H9C0_night_hours.csv.gz", index_col="time", parse_dates=["time"], low_memory=False)
    d = nh[nh.index < "2026"].copy()
    # D18: drop hours flagged as anemometer icing (added 2026-12-15; the first run of parts A2 and B had left them in)
    d = d[~S.clean.icing_mask(S.hourly("C0H9C0")).reindex(d.index).fillna(False).astype(bool)]
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d = d[d.dpd.notna() & d.rain_3h_known.astype(bool)]
    d["rule"] = (d["dpd"] >= DPD_T) & d["no_rain3"]
    d["month"], d["hour"], d["year"] = d.index.month, d.index.hour, d.index.year
    return d


def evening(d, cols):
    ev = d[d.hour.isin([20, 21])].groupby("night").filter(lambda g: len(g) == 2)
    return ev.groupby("night").agg(month=("month", "first"), year=("year", "first"), **{c: (c, "all") for c in cols})


def monthly_ci(e, col, n=1000):
    yrs = e.year.unique(); parts = {y: e[e.year == y] for y in yrs}; out = []
    for _ in range(n):
        s = pd.concat([parts[y] for y in RNG.choice(yrs, len(yrs))]); out.append(s.groupby("month")[col].mean().reindex(range(1, 13)))
    a = np.array(out); return np.nanpercentile(a, 2.5, axis=0), np.nanpercentile(a, 97.5, axis=0)


def part_b():
    d = hehuan()
    e = evening(d, ["rule"])
    full = e.groupby("month").rule.mean(); sub = e[(e.year >= 2020) & (e.year <= 2024)].groupby("month").rule.mean()
    lo, hi = monthly_ci(e, "rule")
    b1 = pd.DataFrame(dict(n_full=e.groupby("month").size(), rule_full=full, full_lo=lo, full_hi=hi, rule_2020_2024=sub, diff=sub - full))
    r = spearmanr(full, sub).correlation
    print(f"B1 rule-only evening clear, {e.year.min()}..{e.year.max()} ({len(e)} nights) vs 2020-2024: Spearman {r:.3f}")
    b1.loc["spearman"] = np.nan; b1.loc["spearman", "rule_full"] = r
    save(b1, "B_hehuan_rule_full_vs_2020_2024", index=True)
    # with satellite (BT tests): as far back as the cache goes
    x = d.join(B.load_bt("C0H9C0")[["bt5"]], how="inner"); x["bt5"] = x.bt5.astype(bool); x["both"] = x.rule & x.bt5
    rows = {}
    for label, g in (("2015-07 到 2024", x[x.year <= 2024]), ("2020 到 2024", x[(x.year >= 2020) & (x.year <= 2024)])):
        ev = evening(g, ["rule", "bt5", "both"])
        if ev.year.nunique() < 3:
            continue
        m = ev.groupby("month").agg(n=("both", "size"), rule=("rule", "mean"), sat=("bt5", "mean"), both=("both", "mean"))
        lo, hi = monthly_ci(ev, "both"); m["both_lo"], m["both_hi"] = lo, hi
        slo, shi = monthly_ci(ev, "bt5"); m["sat_lo"], m["sat_hi"] = slo, shi
        yr = ev.groupby(["year", "month"]).both.mean().unstack("year"); m["both_year_min"], m["both_year_max"] = yr.min(axis=1), yr.max(axis=1)
        m.loc["spearman sat vs both", "both"] = spearmanr(m.sat.iloc[:12], m.both.iloc[:12]).correlation
        rows[label] = m; print(label, "years", sorted(ev.year.unique()))
    if rows:
        save(pd.concat(rows), "B_hehuan_both_clear_monthly", index=True)
        if len(rows) == 2:
            a, b = rows["2015-07 到 2024"].both.iloc[:12], rows["2020 到 2024"].both.iloc[:12]
            print("Spearman both-clear, long vs 2020-2024:", round(spearmanr(a, b).correlation, 3))


# ---------------------------------------------------------------------------------------------------------------- C
def frost_dep(t, rh):
    """Dew-point depression above 0 C; frost-point depression below (RH assumed with respect to water). Magnus/Sonntag."""
    e = rh / 100 * 6.112 * np.exp(17.62 * t / (243.12 + t))
    x = np.log(e / 6.112)
    td = 243.12 * x / (17.62 - x); tf = 272.62 * x / (22.46 - x)
    return np.where(t < 0, t - tf, t - td)


def loyo_rule(d, col, truth="y", direction="ge", and_rain=True):
    p = pd.Series(False, index=d.index); ths = []
    for yv in d.year.unique():
        tr, te = d[d.year != yv], d.year == yv
        t, _ = V.youden_threshold(tr[col], tr[truth], direction); ths.append(t)
        q = (d.loc[te, col] >= t) if direction == "ge" else (d.loc[te, col] <= t)
        p[te] = (q & d.loc[te, "no_rain3"]) if and_rain else q
    return p.astype(bool), float(np.mean(ths))


def part_c():
    d = yushan(); d = d[d.rh.notna() & d.t_air.notna()].copy()
    d["fdep"] = frost_dep(d.t_air.to_numpy(float), d.rh.clip(lower=1).to_numpy(float))
    d["tbin"] = pd.cut(d.t_air, [-99, -5, 0, 99], labels=["< −5°C", "−5 到 0°C", "> 0°C"])
    p_dpd, t_dpd = loyo_rule(d, "dpd"); p_f, t_f = loyo_rule(d, "fdep")
    d["p_dpd"], d["p_f"] = p_dpd, p_f
    rows = []
    for key, g in [("全部", d)] + [(k, g) for k, g in d.groupby("tbin", observed=True)]:
        tb, _ = V.youden_threshold(g.dpd, g.y, "ge")
        ths = [V.youden_threshold(g[g.year != yv].dpd, g[g.year != yv].y, "ge")[0] for yv in g.year.unique()]
        f = lambda s: V.kappa(s.y, s.p_f) - V.kappa(s.y, s.p_dpd)
        lo, hi = ci(g, f, g.year, 1000)
        rows.append(dict(group=key, n=len(g), clear=g.y.mean(), kappa_fixed=V.kappa(g.y, g.rule), kappa_loyo_dpd=V.kappa(g.y, g.p_dpd),
                         kappa_loyo_frost=V.kappa(g.y, g.p_f), diff=f(g), diff_lo=lo, diff_hi=hi, auc_dpd=H.auc(g.y, g.dpd), auc_frost=H.auc(g.y, g.fdep),
                         best_dpd_threshold_in_group=tb, loyo_threshold_mean=float(np.mean(ths)), loyo_threshold_min=float(np.min(ths)), loyo_threshold_max=float(np.max(ths)),
                         median_dpd_minus_frost=float((g.dpd - g.fdep).median())))
    print(f"LOYO thresholds: dpd {t_dpd:.2f}, frost version {t_f:.2f}")
    save(pd.DataFrame(rows), "C_yushan_by_temperature")
    # inside cloud or fog (D19): saturation side
    m = S.manned("467550"); m = m[m.rh.notna() & m.t_air.notna()].copy(); m["fog"] = m.fog.astype(bool); m["clearfog"] = ~m.fog
    m["fdep"] = frost_dep(m.t_air.to_numpy(float), m.rh.clip(lower=1).to_numpy(float))
    m["tbin"] = pd.cut(m.t_air, [-99, -5, 0, 99], labels=["< −5°C", "−5 到 0°C", "> 0°C"])
    a, _ = loyo_rule(m, "dpd", "clearfog", "ge", False); b, _ = loyo_rule(m, "fdep", "clearfog", "ge", False)
    m["a"], m["b"] = ~a, ~b
    rows = []
    for key, g in [("全部", m)] + [(k, g) for k, g in m.groupby("tbin", observed=True)]:
        f = lambda s: V.kappa(s.fog, s.b) - V.kappa(s.fog, s.a); lo, hi = ci(g, f, g.year, 1000)
        rows.append(dict(group=key, n=len(g), fog=g.fog.mean(), kappa_dpd=V.kappa(g.fog, g.a), kappa_frost=V.kappa(g.fog, g.b), diff=f(g), diff_lo=lo, diff_hi=hi,
                         auc_dpd=H.auc(g.fog, -g.dpd), auc_frost=H.auc(g.fog, -g.fdep)))
    save(pd.DataFrame(rows), "C_yushan_fog_by_temperature")
    h = hehuan(); h = h[h.rh.notna() & h.t_air.notna()]
    h = h.assign(fdep=frost_dep(h.t_air.to_numpy(float), h.rh.clip(lower=1).to_numpy(float)))
    h["rule_f"] = (h.fdep >= t_f) & h.no_rain3
    w = h[h.month.isin([10, 11, 12, 1, 2, 3]) & (h.year >= 2020) & (h.year <= 2024)]
    save(pd.DataFrame([dict(period="合歡山冬半年 2020–2024", n=len(w), below0=(w.t_air < 0).mean(), rule=w.rule.mean(), rule_frost=w.rule_f.mean())]), "C_hehuan_winter")


# ---------------------------------------------------------------------------------------------------------------- D
def part_d():
    import week10_checks as W
    stn = C.station("467550")
    d = yushan()
    _, oof, _ = V.loyo(d, ["R_dpd", "E_mh", "E_tcc", "CLIM"])
    d = d.loc[oof.index].join(oof[["R_dpd", "E_mh", "E_tcc", "CLIM"]].astype(bool))
    alt, ill = W.moon_state(d.index, stn.lat, stn.lon, stn.alt_m)
    d["bright"] = (np.asarray(alt) > 10) & (np.asarray(ill) >= 0.5); d["dark"] = np.asarray(alt) < 0
    bt = B.load_bt("467550")[["bt5"]]; prod = H.load_ahi("467550")[["ahi5"]]
    rows = []
    for name, col, g in [("露點差判定規則", "R_dpd", d), ("ERA5 中雲與高雲", "E_mh", d), ("ERA5 總雲量", "E_tcc", d), ("月份氣候平均", "CLIM", d),
                         ("亮度溫度判雲", "bt5", d.join(bt, how="inner")), ("雲產品", "ahi5", d.join(prod, how="inner"))]:
        for lab, s in (("全部", g), ("亮夜", g[g.bright]), ("暗夜", g[g.dark])):
            lo, hi = ci(s, lambda z, c=col: V.kappa(z.y, z[c].astype(bool)), s.index.normalize(), 500)
            rows.append(dict(method=name, moon=lab, n=len(s), obs_clear=s.y.mean(), kappa=V.kappa(s.y, s[col].astype(bool)), kappa_lo=lo, kappa_hi=hi))
    save(pd.DataFrame(rows), "D_moon_subsets")


# ---------------------------------------------------------------------------------------------------------------- E
def part_e():
    import hehuan_himawari as HH
    L = pd.read_csv(C.PROCESSED / "lulin" / "lulin_night_hours.csv.gz", index_col="time", parse_dates=["time"])
    L["no_rain3"] = L["rain_3h_known"].astype(bool) & (L["rain_3h"] == 0)
    L = L[L.dpd.notna() & L.rain_3h_known.astype(bool)].copy(); L["rule"] = (L.dpd >= DPD_T) & L.no_rain3; L["year"] = L.index.year
    fr = {}
    for stn, d in (("467550", S.nights("467550")), ("lulin", L)):
        d = d.join(HH.load_ahi("ahi_points.csv.gz", stn)[["ahi5"]], how="inner"); d = d[d.year.between(2020, 2022)]
        fr[stn] = pd.DataFrame(dict(a=d.ahi5.astype(bool), r=d.rule, x=np.where(d.no_rain3, d.dpd, -99), w=d.index.to_period("W").astype(str)), index=d.index)
    y, l = fr["467550"], fr["lulin"]
    weeks = sorted(set(y.w) | set(l.w)); gy = {k: g for k, g in y.groupby("w")}; gl = {k: g for k, g in l.groupby("w")}
    stat = lambda a, b: (H.auc(b.a, b.x) - H.auc(a.a, a.x), V.kappa(b.a, b.r) - V.kappa(a.a, a.r))
    v = []
    for _ in range(1000):
        pick = RNG.choice(weeks, len(weeks))
        a = pd.concat([gy[k] for k in pick if k in gy]); b = pd.concat([gl[k] for k in pick if k in gl]); v.append(stat(a, b))
    v = np.array(v); d0 = stat(y, l)
    save(pd.DataFrame([dict(measure="鹿林減玉山 AUC", diff=d0[0], lo=np.percentile(v[:, 0], 2.5), hi=np.percentile(v[:, 0], 97.5), standard=-0.05),
                       dict(measure="鹿林減玉山 kappa", diff=d0[1], lo=np.percentile(v[:, 1], 2.5), hi=np.percentile(v[:, 1], 97.5), standard=-0.10)]), "E_lulin_minus_yushan")


if __name__ == "__main__":
    for p in (sys.argv[1:] or list("ABCDE")):
        {"A": part_a, "B": part_b, "C": part_c, "D": part_d, "E": part_e}[p]()
