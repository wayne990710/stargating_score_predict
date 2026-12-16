# -*- coding: utf-8 -*-
"""How much would the rule change if RH below 0 degC is relative to water (WMO-No. 8 definition) and the dew point used water coefficients?
Fixed 2.21 degC threshold; Yushan against manual cloud, other stations as the share of night hours whose verdict changes. Description only (D29).
Output: results/tables/rh_water_check.csv"""
import numpy as np
import pandas as pd

import scope_check as S
from hehuan import config as C, validate as V, clean


def water(d):
    g = np.log(d.rh / 100) + 17.62 * d.t_air / (243.12 + d.t_air)
    return d.t_air - 243.12 * g / (17.62 - g)


rows = []
for n, s in (("玉山", "467550"), ("合歡山", "C0H9C0"), ("昆陽", "C0H990")):
    x = S.nights(s); x = x[(x.year <= 2025) & x.dpd.notna() & x.rh.notna() & x.t_air.notna()]
    if s.startswith("C0H"): x = x[~clean.icing_mask(S.hourly(s)).reindex(x.index).fillna(False).astype(bool)]
    a = x.rule.astype(bool); b = (water(x) >= 2.21) & x.no_rain3; e = x.index.hour.isin([20, 21])
    m = pd.DataFrame(dict(m=x.month, a=a, b=b))[e].groupby("m").mean()
    r = dict(station=n, n=len(x), below0=(x.t_air < 0).mean(), changed=(a != b).mean(), to_clear=(b & ~a).mean(), max_month_diff=(m.b - m.a).abs().max())
    if n == "玉山":
        d = S.manned(s); q = (water(d) >= 2.21) & d.no_rain3; r.update(kappa_ice=V.kappa(d.y, d.rule), kappa_water=V.kappa(d.y, q))
    rows.append(r)
r = pd.DataFrame(rows); r.round(4).to_csv(C.RESULTS / "tables" / "rh_water_check.csv", index=False, encoding="utf-8-sig"); print(r.round(4).to_string())
