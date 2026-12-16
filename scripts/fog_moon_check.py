# -*- coding: utf-8 -*-
"""Moonlight check of the "station inside cloud" truth at Yushan (docs/DECISIONS.md D29, fixed before computing).
Same truth, hours and leave-one-year-out threshold as scope_check.part_b; same bright / dark split as prereview_checks.part_d.
Output: results/tables/fog_moon_*.csv
"""
import numpy as np
import pandas as pd

import himawari_check as H
import scope_check as S
import week10_checks as W
from hehuan import config as C, validate as V

T = C.RESULTS / "tables"; rng = np.random.default_rng(20261216)


def blocks(d, fn, n=1000):
    g = [np.flatnonzero(d.year.to_numpy() == y) for y in d.year.unique()]
    return np.nanpercentile([fn(d.iloc[np.concatenate([g[i] for i in rng.integers(0, len(g), len(g))])]) for _ in range(n)], [2.5, 97.5])


def loyo(d, truth):
    p = pd.Series(False, index=d.index)
    for y in d.year.unique():
        t, _ = V.youden_threshold(d.dpd[d.year != y], ~d[truth][d.year != y], "ge")
        p[d.index[d.year == y]] = d.dpd[d.year == y] < t
    return p


def main():
    stn = C.station("467550"); d = S.manned("467550")
    alt, ill = W.moon_state(d.index, stn.lat, stn.lon, stn.alt_m)
    d["moon"] = np.select([(alt > 10) & (ill >= .5), alt < 0], ["亮夜", "暗夜"], "其他")
    d["pred"] = loyo(d, "fog"); k = lambda s: V.kappa(s.fog, s.pred); rows = []
    for m, g in [("全部", d)] + list(d.groupby("moon")):
        lo, hi = blocks(g, k); a, b = g[~g.y & g.fog], g[~g.y & ~g.fog]
        rows.append(dict(moon=m, n=len(g), fog=g.fog.mean(), pred=g.pred.mean(), kappa=k(g), lo=lo, hi=hi, auc=H.auc(g.fog, -g.dpd),
                         n_notclear_fog=len(a), false_clear_fog=a.rule.mean(), n_notclear_nofog=len(b), false_clear_nofog=b.rule.mean()))
    r = pd.DataFrame(rows); r.round(4).to_csv(T / "fog_moon_split.csv", index=False, encoding="utf-8-sig"); print(r.round(3).to_string())
    z = d[d.moon != "其他"]; B = lambda f: (lambda s: f(s[s.moon == "亮夜"]) - f(s[s.moon == "暗夜"]))
    ex = []
    for n, f in (("kappa", k), ("在雲霧裡比例", lambda s: s.fog.mean()), ("AUC", lambda s: H.auc(s.fog, -s.dpd))):
        lo, hi = blocks(z, B(f)); ex.append(dict(item="亮夜減暗夜 " + n, value=B(f)(z), lo=lo, hi=hi))
    low = d.vis < 1; only = d.sky_obscured.astype(bool) & ~low
    ex += [dict(item="在雲霧裡的小時", value=int(d.fog.sum())), dict(item="其中只靠 -99.7", value=int(only.sum())), dict(item="只靠 -99.7 且能見度缺值", value=int((only & d.vis.isna()).sum())),
           dict(item="兩者都有", value=int((low & d.sky_obscured.astype(bool)).sum()))]
    v = d[d.vis.notna()].copy(); v["fog"] = v.vis < 1; v["pred"] = loyo(v, "fog"); lo, hi = blocks(v, k)
    ex.append(dict(item=f"只用能見度當真值的 kappa（{len(v)} 小時）", value=k(v), lo=lo, hi=hi))
    ex = pd.DataFrame(ex); ex.round(4).to_csv(T / "fog_moon_extra.csv", index=False, encoding="utf-8-sig"); print(ex.round(3).to_string())


if __name__ == "__main__":
    main()
