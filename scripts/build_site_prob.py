# -*- coding: utf-8 -*-
"""Evening-clear probability for the stargazing site (about 2,106 m) from Meifeng (C0I480, 2,165 m). See docs/DECISIONS.md D22.

The threshold is chosen at Alishan (2,413 m, manual cloud), never from the Meifeng result.
Outputs: data/processed/labels/C0I480_night_labels.csv (evening_clear = main threshold, evening_clear_alt = the other one),
         results/tables/c0i480_halfmonth_prob_evening_clear[_alt].csv, c0i480_monthly_prob_evening_clear[_alt].csv,
         results/tables/site_threshold_check_alishan.csv, results/tables/c0i480_rule_used.json
"""
import json

import pandas as pd
import scope_check as S
from hehuan import config as C, climatology as K, nights as N

T = C.RESULTS / "tables"
THRESHOLDS = (2.21, 1.14)      # Yushan, Alishan


def rule(t):
    return {"kind": "R_dpd", "threshold": t}


def alishan_check():
    """Monthly share of evenings with both 20 and 21 LST clear: manual cloud against the rule, same evenings."""
    d = S.manned("467530"); d = d[d.index.hour.isin([20, 21])].copy()
    d["night"] = N.night_date(d.index)
    for t in THRESHOLDS:
        d[f"rule_{t}"] = (d.dpd >= t) & d.no_rain3
    d = d[d.groupby("night").y.transform("size") == 2]
    cols = ["y"] + [f"rule_{t}" for t in THRESHOLDS]
    e = d.groupby("night")[cols].all()
    m = e.groupby(e.index.month).mean(); m["n"] = e.groupby(e.index.month).size()
    m.index.name = "month"
    mae = {t: float((m[f"rule_{t}"] - m.y).abs().mean()) for t in THRESHOLDS}
    rank = {t: float(m[f"rule_{t}"].corr(m.y, method="spearman")) for t in THRESHOLDS}
    m.round(3).to_csv(T / "site_threshold_check_alishan.csv", encoding="utf-8-sig")
    print(m.round(3).to_string()); print("MAE", mae, "rank corr", rank, "nights", len(e), "years", e.index.year.min(), e.index.year.max())
    return mae, rank


def main():
    mae, rank = alishan_check()
    best = min(mae, key=mae.get); other = next(t for t in THRESHOLDS if t != best)
    h = S.hourly("C0I480"); nh = N.night_hours_frame(h[h.index < "2026-01-01"])
    out = pd.DataFrame({"evening_clear": K.proxy_nights(nh, rule(best))["evening_clear"],
                        "evening_clear_alt": K.proxy_nights(nh, rule(other))["evening_clear"]})
    out = out[out.index < "2026-01-01"]
    out.index.name = "night"
    out["source"] = f"proxy_dpd>={best}_alt>={other}"
    out.to_csv(C.PROCESSED / "labels" / "C0I480_night_labels.csv")
    for col in ("evening_clear", "evening_clear_alt"):
        x = out[[col]].astype(float)
        for by, name in (("halfmonth", "halfmonth"), ("month", "monthly")):
            p = K.year_block_bootstrap(x, col, by); p.to_csv(T / f"c0i480_{name}_prob_{col}.csv")
            if by == "month":
                print(col, "\n", p.to_string())
    json.dump({"threshold": best, "alt_threshold": other, "chosen_at": "467530", "monthly_mae": mae, "monthly_rank_corr": rank},
              open(T / "c0i480_rule_used.json", "w", encoding="utf-8"), indent=1)


if __name__ == "__main__":
    main()
