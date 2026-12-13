# -*- coding: utf-8 -*-
"""Sensitivity and leave-one-year-out backtest of the date recommender (docs/DECISIONS.md D27).

Sites: hehuan = Meifeng C0I480 (proxy), summit = C0H9C0 (proxy), taipei = 466920 (manual cloud). 2026 excluded.
Outputs: results/tables/recommender_sensitivity.csv, recommender_backtest.csv, recommender_backtest_by_year.csv,
         recommender_backtest_moon_shift.csv, results/figures/fig_recommender_backtest.png
"""
import sys
import pathlib

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from hehuan import config as C, climatology as K, nights as N   # noqa: E402
from hehuan.astro import night_ephem                             # noqa: E402
import recommend as R                                            # noqa: E402

T, F = C.RESULTS / "tables", C.RESULTS / "figures"
HOURS = C.NIGHT_HOURS
DPD = (1.14, 1.71, 2.21, 2.71, 3.21)
MAIN_DPD, MAIN_DEF = 2.21, "20與21時皆晴"
RNG = np.random.default_rng(0)


def hourly(stn):
    h = pd.read_csv(C.PROCESSED / "hourly" / f"{stn}_hourly.csv.gz", index_col="time", parse_dates=["time"], low_memory=False)
    h = h[~h.index.duplicated()].sort_index()
    return h[h.index < "2026-01-01"]


def half(idx):
    return idx.month.astype(str).str.zfill(2) + np.where(idx.day <= 15, "a", "b")


def night_matrix(clear: pd.Series, valid: pd.Series) -> pd.DataFrame:
    """night x hour matrix of 1/0/NaN (NaN = no valid reading)."""
    v = clear.astype(float).where(valid)
    v = v[v.index.hour.isin(HOURS)]
    d = pd.DataFrame({"v": v.to_numpy(), "night": N.night_date(v.index), "hour": v.index.hour})
    return d.pivot_table(index="night", columns="hour", values="v", dropna=False).reindex(columns=HOURS)


def longest_run(row):
    best = cur = 0
    for x in row:
        cur = cur + 1 if x == 1 else 0
        best = max(best, cur)
    return best


def definitions(m: pd.DataFrame) -> pd.DataFrame:
    ev = m[[20, 21]]
    e4 = m[[20, 21, 22, 23]]
    out = pd.DataFrame(index=m.index)
    out["20與21時皆晴"] = ev.min(axis=1).where(ev.notna().all(axis=1))
    out["20或21時任一晴"] = ev.max(axis=1).where(ev.notna().all(axis=1))
    out["20到23時皆晴"] = e4.min(axis=1).where(e4.notna().all(axis=1))
    run = m.apply(lambda r: longest_run(r.to_numpy()), axis=1)
    out["整夜連續3小時晴"] = (run >= 3).astype(float).where(m.notna().sum(axis=1) >= 6)
    return out


def halfmonth_prob(s: pd.Series) -> pd.Series:
    s = s.dropna()
    return s.groupby(half(s.index)).mean()


def sensitivity():
    rows = []
    for site, stn in (("hehuan", "C0I480"), ("summit", "C0H9C0")):
        nh = N.night_hours_frame(hourly(stn))
        variants = {}
        for t in DPD:
            rule = {"kind": "R_dpd", "threshold": t}
            defs = definitions(night_matrix(K.apply_rule(nh, rule), K.hourly_valid(nh, rule)))
            for name in defs:
                variants[(t, name)] = defs[name]
        lab = R.load_labels(stn)["evening_clear"].dropna()
        main = variants[(MAIN_DPD, MAIN_DEF)].dropna()
        j = pd.concat([lab, main], axis=1, keys=["file", "calc"]).dropna()
        assert len(j) == len(lab) and (j.file == j.calc).all(), f"{stn}: main variant differs from label file"
        rows += compare(site, variants, (MAIN_DPD, MAIN_DEF), "露點差門檻°C")
    h = hourly("466920")
    c = h["cloud_manual_eff"]
    variants = {}
    for k in (1, 2, 3):
        defs = definitions(night_matrix(c <= k, c.notna()))
        for name in ("20與21時皆晴", "20或21時任一晴"):
            variants[(k, name)] = defs[name]
    lab = R.load_labels("466920")["evening_clear"].dropna()
    j = pd.concat([lab, variants[(2, MAIN_DEF)]], axis=1, keys=["file", "calc"]).dropna()
    assert len(j) == len(lab) and (j.file == j.calc).all(), "taipei main variant differs from label file"
    rows += compare("taipei", variants, (2, MAIN_DEF), "雲量上限成")
    out = pd.DataFrame(rows)
    out.to_csv(T / "recommender_sensitivity.csv", index=False, encoding="utf-8-sig")
    return out


def compare(site, variants, main_key, tname):
    base = halfmonth_prob(variants[main_key])
    top = set(base.nlargest(6).index)
    rows = []
    for (t, name), s in variants.items():
        p = halfmonth_prob(s).reindex(base.index)
        rho = spearmanr(base, p).correlation
        same = len(top & set(p.nlargest(6).index))
        rows.append(dict(site=site, 參數=tname, 門檻=t, 定義=name, 夜數=int(s.notna().sum()), 全期比例=round(s.mean(), 3),
                         半月排序相關=round(rho, 3), 前6半月相同數=same, 排序穩定=bool(rho >= 0.8 and same >= 4),
                         主要版本=(t, name) == main_key, 最好的半月=" ".join(sorted(p.nlargest(3).index))))
    return rows


def astro_frac(nights, site):
    cfg = R.SITES[site]; st = C.station(cfg["stn"])
    lat, lon, elev = cfg.get("loc", (st.lat, st.lon, st.alt_m))
    out = []
    for d in nights:
        a = night_ephem(d.date(), lat, lon, elev)
        if cfg["window"] == "night":
            out.append(a["dark_hours"] / a["night_hours"] if a["night_hours"] else 0.0)
        else:
            out.append(a["dark_hours_evening"] / a["evening_hours"] if a["evening_hours"] else 0.0)
    return pd.Series(out, index=nights)


def top_share(score, y, frac=0.2):
    """(expected successes among the top `frac` nights, k). Ties at the cut are counted proportionally."""
    k = int(np.ceil(len(score) * frac))
    cut = np.sort(score.to_numpy())[::-1][k - 1]
    above, tie = score > cut, score == cut
    w = (k - above.sum()) / tie.sum()
    return y[above].sum() + w * y[tie].sum(), k


def backtest():
    rows, by_year, shifts = [], [], []
    for site in ("hehuan", "summit", "taipei"):
        stn = R.SITES[site]["stn"]
        d = pd.DataFrame({"y": R.load_labels(stn)["evening_clear"].dropna()})
        d["year"], d["half"] = d.index.year, half(d.index)
        grid = astro_frac(pd.date_range(d.index.min(), d.index.max(), freq="D"), site)
        d["moon"] = grid.reindex(d.index)
        d["clim"] = np.nan
        for yr in d.year.unique():
            te = d.year == yr
            d.loc[te, "clim"] = d.loc[te, "half"].map(d[~te].groupby("half").y.mean())
        d["score"] = d.clim * d.moon
        d["usable"] = ((d.y == 1) & (d.moon >= 0.5)).astype(float)
        keep = d.groupby("year").y.transform("size") >= 100
        d = d[keep & d.clim.notna()]
        years = sorted(d.year.unique())
        per = {}
        for yr, g in d.groupby("year"):
            per[yr] = dict(n=len(g), y=g.y.sum(), u=g.usable.sum())
            for rk in ("clim", "moon", "score"):
                per[yr][f"{rk}_y"], per[yr]["k"] = top_share(g[rk], g.y)
                per[yr][f"{rk}_u"], _ = top_share(g[rk], g.usable)
                by_year.append(dict(site=site, year=yr, 排法=rk, 夜數=len(g), 晴夜比例=round(g.y.mean(), 3),
                                    前20比例=round(per[yr][f"{rk}_y"] / per[yr]["k"], 3),
                                    倍數=round(per[yr][f"{rk}_y"] / per[yr]["k"] / g.y.mean(), 3) if g.y.mean() else np.nan))
        P = pd.DataFrame(per).T

        def lift(p, col, ev):
            return (p[col].sum() / p["k"].sum()) / (p[ev].sum() / p["n"].sum())

        picks = [RNG.choice(years, len(years)) for _ in range(1000)]
        for rk, name in (("clim", "只看氣候"), ("moon", "只看月亮"), ("score", "分數")):
            for ev, evname, suffix in (("y", "傍晚晴", "_y"), ("u", "晴且無月比例≥0.5", "_u")):
                b = [lift(P.loc[pk], rk + suffix, ev) for pk in picks]
                lo, hi = np.nanpercentile(b, [2.5, 97.5])
                yl = [P.loc[y, rk + suffix] / P.loc[y, "k"] / (P.loc[y, ev] / P.loc[y, "n"]) for y in years if P.loc[y, ev] > 0]
                rows.append(dict(site=site, 排法=name, 成功事件=evname, 年數=len(years), 夜數=int(P.n.sum()),
                                 全部比例=round(P[ev].sum() / P.n.sum(), 3), 前20比例=round(P[rk + suffix].sum() / P.k.sum(), 3),
                                 倍數=round(lift(P, rk + suffix, ev), 3), 區間下限=round(lo, 3), 區間上限=round(hi, 3),
                                 各年最小=round(min(yl), 2), 各年最大=round(max(yl), 2)))
        # AUC inside each held-out year (pooling years would mix the leave-one-out levels), then averaged
        ay = pd.Series({y: roc_auc_score(g.y, g.clim) for y, g in d.groupby("year") if g.y.nunique() == 2})
        ab = [ay.reindex(pk).mean() for pk in picks]
        lo, hi = np.nanpercentile(ab, [2.5, 97.5])
        rows.append(dict(site=site, 排法="只看氣候", 成功事件="傍晚晴（各年 AUC 平均）", 年數=len(ay), 夜數=len(d),
                         全部比例=round(d.y.mean(), 3), 倍數=round(ay.mean(), 3), 區間下限=round(lo, 3), 區間上限=round(hi, 3),
                         各年最小=round(ay.min(), 2), 各年最大=round(ay.max(), 2)))
        # placebo for the moon-only ranking: the same moon series shifted by 0-29 days
        for k in range(0, 30):
            mk = grid.shift(k).reindex(d.index)
            tot_s = tot_k = 0.0
            for yr, g in d.groupby("year"):
                gm = mk[g.index].dropna()
                a, kk = top_share(gm, g.y[gm.index]); tot_s += a; tot_k += kk
            shifts.append(dict(site=site, 位移天數=k, 倍數=round(tot_s / tot_k / d.y.mean(), 3)))
        print(site, "corr(moon, clim) =", round(d.moon.corr(d.clim), 3), "| corr(moon, y) =", round(d.moon.corr(d.y), 3))
    out = pd.DataFrame(rows); out.to_csv(T / "recommender_backtest.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(by_year).to_csv(T / "recommender_backtest_by_year.csv", index=False, encoding="utf-8-sig")
    sh = pd.DataFrame(shifts); sh.to_csv(T / "recommender_backtest_moon_shift.csv", index=False, encoding="utf-8-sig")
    print(sh.pivot(index="位移天數", columns="site", values="倍數").T.to_string())
    print(sh.groupby("site").倍數.agg(["min", "max", "mean", "std"]).round(3))
    return out


def figure(bt):
    d = bt[bt.成功事件 == "傍晚晴"]
    fig, ax = plt.subplots(figsize=(8, 4))
    names = {"hehuan": "合歡山觀星園（梅峰站）", "summit": "合歡山站 3,402 m", "taipei": "臺北"}
    for i, (rk, c) in enumerate((("只看氣候", "tab:blue"), ("只看月亮", "tab:gray"), ("分數", "tab:green"))):
        g = d[d.排法 == rk].set_index("site").loc[list(names)]
        x = np.arange(3) + (i - 1) * 0.25
        ax.bar(x, g.倍數, 0.23, color=c, label=rk)
        ax.errorbar(x, g.倍數, yerr=[g.倍數 - g.區間下限, g.區間上限 - g.倍數], fmt="none", ecolor="k", capsize=3)
    ax.axhline(1, color="k", lw=1, ls="--")
    ax.set_xticks(range(3)); ax.set_xticklabels(names.values()); ax.set_ylabel("前 20% 晚上的晴夜比例 ÷ 全部晚上")
    ax.set_title("逐年留一回測：照排法挑出的晚上有沒有比較常晴", fontsize=10); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(F / "fig_recommender_backtest.png", dpi=130); plt.close(fig)


if __name__ == "__main__":
    pd.set_option("display.width", 250)
    s = sensitivity()
    print(s.drop(columns=["參數"]).to_string(index=False))
    b = backtest()
    print(b.to_string(index=False))
    figure(b)
