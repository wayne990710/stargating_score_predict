# -*- coding: utf-8 -*-
"""Radiosonde humidity above the stations (docs/DECISIONS.md D23, fixed before computing).
1  Does humidity above Yushan (500/400/300 hPa, Taipei 20 LST) add to the station rule? 2  Does it explain the false clears?
3  How deep is the moisture when Meifeng is nearly saturated?  Sensitivity: Hualien 2009-2012.
Outputs: results/tables/sonde_*.csv
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import scope_check as S
import himawari_check as H
from hehuan import config as C, validate as V

T = C.RESULTS / "tables"; LEV = [850, 700, 500, 400, 300]; UP = ["d500", "d400", "d300"]


def save(df, name):
    df.round(3).to_csv(T / f"sonde_{name}.csv", index=False, encoding="utf-8-sig"); print(f"\n=== {name}"); print(df.round(3).to_string())


def moist(t, d):
    """Poore et al. (1995) dew-point-depression thresholds for a cloud layer."""
    return d < np.select([t > 0, t >= -20], [1.7, 3.4], 5.2)


def sonde(name):
    p = pd.read_csv(C.PROCESSED / "igra" / f"{name}_profiles.csv.gz", parse_dates=["time"])
    p = p[(p.time.dt.hour == 20) & p.dpd.notna()]
    a = p[p.p.isin(LEV)].drop_duplicates(["time", "p"]); a = a.assign(m=moist(a.t, a.dpd), p=a.p.astype(int))
    o = a.pivot(index="time", columns="p", values="dpd").add_prefix("d").join(a.pivot(index="time", columns="p", values="m").add_prefix("m"))
    q = p[(p.p <= 620) & (p.p >= 300)]
    moist_s = pd.Series(moist(q.t, q.dpd), index=q.index); o["moist_any"] = moist_s.groupby(q.time).any()
    return o


def loyo(d, feats):
    out = pd.Series(np.nan, index=d.index); cl = pd.Series(False, index=d.index)
    for y in d.year.unique():
        tr, te = d[d.year != y], d[d.year == y]
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)).fit(tr[feats], tr.y)
        out[te.index] = m.predict_proba(te[feats])[:, 1]
        t, _ = V.youden_threshold(pd.Series(m.predict_proba(tr[feats])[:, 1], index=tr.index), tr.y, "ge"); cl[te.index] = out[te.index] >= t
    return out, cl


def boot(d, fn, n=1000):
    rng = np.random.default_rng(20261209); g = [np.flatnonzero(d.year.to_numpy() == y) for y in d.year.unique()]
    return np.nanpercentile([fn(d.iloc[np.concatenate([g[i] for i in rng.integers(0, len(g), len(g))])]) for _ in range(n)], [2.5, 97.5])


def check(name):
    y = V.prepare(S.nights("467550"), (20,)); y = y[y.year <= 2020]
    d = y.join(sonde(name), how="inner").dropna(subset=UP + ["e_mh"]).copy()
    d["wet3"] = (~d.no_rain3).astype(float); d["dmin"] = d[UP].min(axis=1); d["moist_up"] = d[["m500", "m400", "m300"]].astype(bool).any(axis=1)
    st = ["dpd", "wet3"]; sets = {"測站": st, "測站＋探空": st + UP, "測站＋ERA5 中高雲": st + ["e_mh"], "三者": st + UP + ["e_mh"], "只用探空": UP}
    r1 = []
    for k, f in sets.items():
        d[k], cl = loyo(d, f); ka = V.kappa(d.y, cl)
        ci = boot(d, lambda x: H.auc(x.y, x[k]) - H.auc(x.y, x["測站"])) if k != "測站" else (np.nan, np.nan)
        r1.append(dict(sonde=name, features=k, n=len(d), clear=d.y.mean(), auc=H.auc(d.y, d[k]), kappa=ka, gain=H.auc(d.y, d[k]) - H.auc(d.y, d["測站"]), gain_lo=ci[0], gain_hi=ci[1]))
    r2 = []
    for s, g in [("全年", d[d.rule])] + list(d[d.rule].groupby(S.HH.season_of(d[d.rule].month))):
        for k, v in (("500–300 hPa 最小露點差", g.dmin), ("ERA5 中高雲", -g.e_mh), ("測站露點差", g.dpd)):
            lo, hi = boot(g.assign(v=v), lambda x: H.auc(x.y, x.v)) if s == "全年" else (np.nan, np.nan)
            r2.append(dict(sonde=name, season=s, measure=k, n=len(g), n_not_clear=int((~g.y).sum()), auc=H.auc(g.y, v), auc_lo=lo, auc_hi=hi, clear_when_moist=g.y[g.moist_up].mean(), clear_when_dry=g.y[~g.moist_up].mean(),
                           moist_share=g.moist_up.mean(), clear_when_moist_any=g.y[g.moist_any.astype(bool)].mean(), clear_when_dry_any=g.y[~g.moist_any.astype(bool)].mean()))
    return r1, r2


def meifeng():
    m = S.nights("C0I480") if (C.PROCESSED / "night_hours" / "C0I480_night_hours.csv.gz").exists() else S.hourly("C0I480")
    m = m[(m.index.hour == 20) & (m.index >= "2016") & (m.index < "2021") & m.dpd.notna()]
    d = m[["dpd"]].join(sonde("taipei"), how="inner").dropna(subset=["m850", "m700"]); d["wet"] = d.dpd < 0.74
    h = S.nights("C0H9C0"); ice = S.clean.icing_mask(S.hourly("C0H9C0")); h = h[~ice.reindex(h.index).fillna(False).astype(bool)]
    d = d.join(h[["rule"]].rename(columns={"rule": "hehuan_clear"}))
    rows = []
    for (s, w), g in d.groupby([S.HH.season_of(d.index.month.to_series(index=d.index)), "wet"]):
        rows.append(dict(season=s, meifeng="接近飽和" if w else "較乾", n=len(g), moist850=g.m850.astype(bool).mean(), moist700=g.m700.astype(bool).mean(),
                         d850_median=g.d850.median(), d700_median=g.d700.median(), hehuan_clear=g.hehuan_clear.dropna().astype(bool).mean(), n_hehuan=int(g.hehuan_clear.notna().sum())))
    return rows


if __name__ == "__main__":
    a, b = check("taipei"); c, e = check("hualien")
    save(pd.DataFrame(a + c), "adds_to_station"); save(pd.DataFrame(b + e), "false_clear"); save(pd.DataFrame(meifeng()), "meifeng_depth")
