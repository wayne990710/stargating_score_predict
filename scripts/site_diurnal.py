# -*- coding: utf-8 -*-
"""Does waiting into the night help at the stargazing site? Day-night course of near-saturation at Meifeng (C0I480, 2,165 m), 2016-2025.
Near-saturated = dew-point depression < 0.74 degC (Alishan fog threshold, D21); not the same as fog (37 % at Alishan).
Descriptive, suggested in the interview of 2026-12-09; no criterion was fixed beforehand.
Outputs: results/tables/site_diurnal_*.csv, results/figures/fig_meifeng_diurnal.png
"""
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import scope_check as S
from hehuan import config as C

plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
T, FOG_T = C.RESULTS / "tables", 0.74
HOURS = [14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 0, 1, 2, 3, 4, 5]
SEASONS = {"夏半年（6 到 9 月）": (6, 7, 8, 9), "冬半年（10 到 3 月）": (10, 11, 12, 1, 2, 3)}


def boot(x, key, n=1000):
    """Share of True with a 95 % interval from resampling years."""
    g = pd.DataFrame(dict(x=x.astype(float), y=key)).groupby("y").x.agg(["sum", "count"]).to_numpy()
    k = np.random.default_rng(0).integers(0, len(g), (n, len(g))); s = g[k].sum(axis=1)
    return (x.mean(), *np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5]), len(x))


def main():
    h = S.hourly("C0I480"); h = h[(h.index >= "2016") & (h.index < "2026") & h.dpd.notna()]
    rows, stay = [], []
    for s, ms in SEASONS.items():
        d = h[h.index.month.isin(ms)]
        for hr in HOURS:
            x = d[d.index.hour == hr].dpd < FOG_T
            rows.append((s, hr, *boot(x, x.index.year)))
        for start in (17, 20):
            a = d[(d.index.hour == start) & (d.dpd < FOG_T)]
            for end in (22, 0, 4):
                later = h.dpd.reindex(a.index + pd.Timedelta(hours=(end - start) % 24)); later.index = a.index; later = later.dropna()
                for name, thr in (("not_near_saturated", FOG_T), ("dpd_ge_114", 1.14), ("dpd_ge_221", 2.21)):
                    stay.append((s, start, end, name, *boot(later >= thr, later.index.year)))
    c = ["share", "ci_lo", "ci_hi", "n"]
    r = pd.DataFrame(rows, columns=["season", "hour"] + c); r.round(3).to_csv(T / "site_diurnal_near_saturated.csv", index=False, encoding="utf-8-sig")
    q = pd.DataFrame(stay, columns=["season", "start", "end", "measure"] + c); q.round(3).to_csv(T / "site_diurnal_clearing.csv", index=False, encoding="utf-8-sig")
    print(r.round(3).to_string()); print(q.round(3).to_string())
    fig, ax = plt.subplots(figsize=(6.6, 3.5), dpi=220)
    for (s, g), col, m in zip(r.groupby("season", sort=False), ("#d1671b", "#0b63a5"), "os"):
        x = range(len(g)); ax.plot(x, 100 * g.share, marker=m, ms=4.5, c=col, label=s); ax.fill_between(x, 100 * g.ci_lo, 100 * g.ci_hi, color=col, alpha=.15, lw=0)
    ax.set_xticks(range(len(HOURS))); ax.set_xticklabels([f"{i:02d}" for i in HOURS]); ax.set(ylim=(0, 100), xlabel="時刻（時）", ylabel="接近飽和的比例（%）")
    ax.grid(alpha=.25); ax.legend(frameon=False, loc="upper left", fontsize=9); fig.tight_layout(); fig.savefig(C.RESULTS / "figures" / "fig_meifeng_diurnal.png"); plt.close(fig)


if __name__ == "__main__":
    main()
