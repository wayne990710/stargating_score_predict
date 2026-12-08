# -*- coding: utf-8 -*-
"""The club's stargazing site is near 2,100 m, not at the Hehuanshan station (3,402 m). Compare Hehuanshan with Meifeng
(C0I480, 2,165 m, about 1 km from the site). Set-up fixed beforehand in docs/DECISIONS.md D21.
Meifeng has no cloud observation: only the difference between the two heights is described.
Control pair with manual cloud: Yushan (3,845 m) and Alishan (2,413 m), same hours, 20/21 LST 2008-2021.
Outputs: results/tables/site_height_*.csv
"""
import numpy as np
import pandas as pd
import scope_check as S
from hehuan import config as C, clean, validate as V, nights as N

T = C.RESULTS / "tables"
Y_T, A_T, FOG_T = 2.21, 1.14, 0.74     # Yushan clear, Alishan clear, Alishan fog


def save(df, name, index=False):
    df.round(3).to_csv(T / f"site_height_{name}.csv", index=index, encoding="utf-8-sig")
    print(f"\n=== {name}"); print(df.round(3).to_string())


def station(stn):
    h = S.hourly(stn)
    if stn.startswith("C0H9C0"):
        h = h[~clean.icing_mask(h).reindex(h.index).fillna(False).astype(bool)]
    d = N.night_hours_frame(h); d = d[d.index.hour != 5]
    d = d[d.dpd.notna() & d.rain_3h_known.astype(bool)]
    nr = d.rain_3h == 0
    return pd.DataFrame(dict(dpd=d.dpd, rh=d.rh, t=d.t_air, y=(d.dpd >= Y_T) & nr, a=(d.dpd >= A_T) & nr, wet=d.dpd < FOG_T, night=d.night))


def qc():
    h = S.hourly("C0I480"); r = h[(h.precip >= 1) & (h.precip.shift(1) > 0) & (h.t_air > 0) & h.rh.notna()]
    g = r.groupby(r.index.year).rh
    n = h[h.index.hour.isin(C.NIGHT_HOURS)]
    p95 = n.groupby(n.index.to_period("M")).rh.quantile(.95)
    q = pd.DataFrame(dict(n_rain=g.size(), rh_median_raining=g.median(), rh_ge95=g.apply(lambda x: (x >= 95).mean())))
    q["min_monthly_p95"] = p95.groupby(p95.index.year).min(); q["rh_valid"] = h.rh.notna().groupby(h.index.year).mean()
    save(q, "meifeng_rh_quality", True)
    return q.index[(q.rh_median_raining >= 90)]


def main():
    ok = qc()
    m, h = station("C0I480"), station("C0H9C0")
    j = h.join(m, rsuffix="_m", how="inner"); j = j[j.index.year.isin(ok) & (j.index.year >= 2016) & (j.index.year <= 2025)]
    j["month"] = j.index.month; j["half"] = np.where(j.index.hour >= 20, "前半夜 20–23 時", "後半夜 00–04 時")
    print("hours", len(j), "years", sorted(j.index.year.unique()))

    def row(g):
        c = g[g.y]
        return pd.Series(dict(n=len(g), hehuan_clear=g.y.mean(), meifeng_clear_221=g.y_m.mean(), meifeng_clear_114=g.a_m.mean(),
                              meifeng_wet=g.wet_m.mean(), hehuan_wet=g.wet.mean(), n_hehuan_clear=len(c),
                              meifeng_clear_221_when_hehuan_clear=c.y_m.mean(), meifeng_clear_114_when_hehuan_clear=c.a_m.mean(),
                              meifeng_wet_when_hehuan_clear=c.wet_m.mean(),
                              meifeng_clear_221_when_hehuan_not=g.y_m[~g.y].mean(), kappa_221=V.kappa(g.y, g.y_m), kappa_114=V.kappa(g.y, g.a_m)))
    season = S.HH.season_of(j.month)
    out = [row(j).rename(("全年", "整夜"))] + [row(g).rename((s, b)) for (s, b), g in j.groupby([season, "half"])] + \
          [row(g).rename(("全年", b)) for b, g in j.groupby("half")]
    save(pd.DataFrame(out), "meifeng_vs_hehuan", True)
    save(j.groupby("month").apply(row), "meifeng_vs_hehuan_monthly", True)
    ev = j[j.index.hour.isin([20, 21])]; ev = ev[ev.groupby("night").y.transform("size") == 2]
    e = ev.groupby("night").agg(month=("month", "first"), hehuan=("y", "all"), meifeng_221=("y_m", "all"), meifeng_114=("a_m", "all"))
    e["hehuan_only_114"] = e.hehuan & ~e.meifeng_114; e["meifeng_only_114"] = ~e.hehuan & e.meifeng_114
    k = e.groupby("month").mean(); k["n"] = e.groupby("month").size(); k.loc["all"] = e.drop(columns="month").mean(); save(k, "evening_monthly", True)
    # control pair with truth
    y, a = S.manned("467550"), S.manned("467530")
    a["r114"] = (a.dpd >= A_T) & a.no_rain3; a["wet"] = a.dpd < FOG_T
    c = y[["y", "rule", "month"]].join(a[["y", "rule", "r114", "wet", "fog"]], rsuffix="_a", how="inner"); rows = []
    for s, g in [("全年", c)] + list(c.groupby(S.HH.season_of(c.month))):
        rows.append(dict(season=s, n=len(g), manual_high=g.y.mean(), manual_low=g.y_a.mean(), low_clear_when_high_clear_manual=g.y_a[g.y].mean(),
                         low_fog_when_high_clear_manual=g.fog[g.y].mean(), rule_high=g.rule.mean(), rule221_low=g.rule_a.mean(), rule114_low=g.r114.mean(),
                         rule221_low_when_high=g.rule_a[g.rule].mean(), rule114_low_when_high=g.r114[g.rule].mean(), wet_low_when_high=g.wet[g.rule].mean(),
                         fog_low_when_wet=g.fog[g.wet].mean(), clear_low_when_rule114=g.y_a[g.r114].mean()))
    save(pd.DataFrame(rows), "control_yushan_alishan")


if __name__ == "__main__":
    main()
