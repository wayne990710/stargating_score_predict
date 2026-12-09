# -*- coding: utf-8 -*-
"""Probability that a station is inside cloud or fog, from surface T / Td (docs/DECISIONS.md D24, fixed before computing).
A  Logistic models, leave one year out: dew-point depression alone (A) or with persistence, rain and wind (B).
B  Can the probability be moved from one station to another?  Train on one, apply to another; then Meifeng as a range.
C  Skill scores that do not depend on how common the event is (SEDS, Peirce; Hogan et al. 2009) for the existing rules.
Outputs: results/tables/cloudprob_*.csv
"""
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

import scope_check as S
import himawari_check as H
import hehuan_himawari as HH
from hehuan import config as C, validate as V

T = C.RESULTS / "tables"; FOG_T = 0.74
SETS = {"甲": ["dpd"], "乙": ["dpd", "sat6", "wet3", "wind"]}
STN = (("467550", "玉山"), ("467530", "阿里山"), ("466910", "鞍部"))
rng = np.random.default_rng(20261209)


def save(df, name):
    df.round(3).to_csv(T / f"cloudprob_{name}.csv", index=False, encoding="utf-8-sig"); print(f"\n=== {name}"); print(df.round(3).to_string())


def features(d, stn):
    """Hours with dpd < 0.74 among the six hours before (at least four valid), rain in the last 3 h."""
    h = S.hourly(stn)["dpd"].asfreq("h"); w = (h < FOG_T).astype(float).where(h.notna())
    d["sat6"] = w.shift(1).rolling(6, min_periods=4).mean().reindex(d.index) * 6
    d["wet3"] = (~d.no_rain3).astype(float)
    return d


def fit(d, f):
    return make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)).fit(d[f], d.fog)


def blocks(d, fn, n=1000):
    g = [np.flatnonzero(d.year.to_numpy() == y) for y in d.year.unique()]
    return np.nanpercentile([fn(d.iloc[np.concatenate([g[i] for i in rng.integers(0, len(g), len(g))])]) for _ in range(n)], [2.5, 97.5])


def scores(y, p):
    y, p = np.asarray(y, bool), np.asarray(p, bool); n = len(y); a, b, c = (y & p).sum(), (~y & p).sum(), (y & ~p).sum(); d = n - a - b - c
    return dict(kappa=V.kappa(y, p), peirce=a / (a + c) - b / (b + d), seds=np.log((a + b) / n * (a + c) / a) / np.log(a / n))


def main():
    D = {}; rows = []
    for stn, name in STN:
        d = features(S.manned(stn), stn).dropna(subset=["dpd", "sat6", "wind"]).copy(); base = pd.Series(np.nan, index=d.index)
        for k, f in SETS.items():
            d[k] = np.nan
            for y in d.year.unique():
                te = d.year == y; d.loc[te, k] = fit(d[~te], f).predict_proba(d.loc[te, f])[:, 1]; base[te] = d.fog[~te].mean()
        for k in SETS:
            g = blocks(d, lambda x: H.auc(x.fog, x[k]) - H.auc(x.fog, x["甲"])) if k != "甲" else (np.nan, np.nan)
            rows.append(dict(station=name, model=k, n=len(d), fog=d.fog.mean(), auc=H.auc(d.fog, d[k]), gain=H.auc(d.fog, d[k]) - H.auc(d.fog, d["甲"]), gain_lo=g[0], gain_hi=g[1],
                             bss=1 - ((d[k] - d.fog) ** 2).mean() / ((base - d.fog) ** 2).mean(), p_mean=d[k].mean()))
        D[name] = d
    r = pd.DataFrame(rows); save(r, "models")
    b = r[(r.model == "乙") & (r.station == "阿里山")].iloc[0]; use = "乙" if b.gain >= .01 and b.gain_lo > 0 else "甲"; F = SETS[use]; print("採用", use)
    cal = []
    for n, d in D.items():
        for q, g in d.groupby(pd.cut(d[use], [0, .1, .2, .3, .4, .6, .8, 1])): cal.append(dict(station=n, bin=str(q), n=len(g), p=g[use].mean(), fog=g.fog.mean()))
    save(pd.DataFrame(cal), "calibration")
    M = {n: fit(d, F) for n, d in D.items()}; tr = []
    for a in D:
        for c in D:
            if a == c: continue
            p = M[a].predict_proba(D[c][F])[:, 1]; y = D[c].fog
            tr.append(dict(train=a, test=c, auc=H.auc(y, pd.Series(p, index=y.index)), p_mean=p.mean(), fog=y.mean(), diff=p.mean() - y.mean(), ok=abs(p.mean() - y.mean()) <= .05))
    save(pd.DataFrame(tr), "transfer")
    m = S.hourly("C0I480"); m = m[(m.index >= "2016") & (m.index < "2026") & m.index.hour.isin([20, 0, 4])].copy()
    m["no_rain3"] = m.rain_3h_known.astype(bool) & (m.rain_3h == 0); m = m[m.rain_3h_known.astype(bool)]; m["hour"], m["month"] = m.index.hour, m.index.month; m = features(m, "C0I480").dropna(subset=["dpd", "sat6", "wind"]); out = []
    for n in ("玉山", "阿里山"): m[n] = M[n].predict_proba(m[F])[:, 1]
    for (s, h), g in m.groupby([HH.season_of(m.month), "hour"]):
        out.append(dict(season=s, hour=h, n=len(g), near_saturated=(g.dpd < FOG_T).mean(), p_alishan=g["阿里山"].mean(), p_yushan=g["玉山"].mean(),
                        p_alishan_when_sat=g["阿里山"][g.dpd < FOG_T].mean(), p_yushan_when_sat=g["玉山"][g.dpd < FOG_T].mean()))
    save(pd.DataFrame(out), "meifeng")
    sc = []
    for stn, name, _ in S.MANNED:
        d = S.manned(stn)
        for tag, y, p in (("晴：固定規則 2.21", d.y, d.rule), ("在雲霧裡：露點差 < 0.74", d.fog, d.dpd < FOG_T), ("在雲霧裡：露點差 < 2.21", d.fog, d.dpd < 2.21)):
            if y.sum() < 30: continue
            z = pd.DataFrame(dict(y=y, p=p, year=d.year)); row = dict(station=name, rule=tag, n=len(z), base_rate=y.mean(), **scores(y, p))
            for k in ("kappa", "peirce", "seds"): row[k + "_lo"], row[k + "_hi"] = blocks(z, lambda x: scores(x.y, x.p)[k], 500)
            sc.append(row)
    save(pd.DataFrame(sc), "scores")


if __name__ == "__main__":
    main()
