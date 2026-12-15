# -*- coding: utf-8 -*-
"""D28: descriptive and inferential statistics for the report. No threshold or model is changed here.
Descriptive : Yushan 20/21 LST hours with manual cloud, 2008-2021.
t-test      : clear vs not clear, paired over the 14 yearly means (hours are autocorrelated), plus hourly Cohen's d.
ANOVA       : month effect on (1) Yushan observed clear share, (2) Hehuanshan evening both-clear share; year x month cells.
              Tukey HSD for (2), Kruskal-Wallis as a check.
Regression  : year x month predicted clear share (leave-one-year-out predictions from ml_check.py) vs observed; slope, R2, NSE, RMSE.
Outputs     : results/tables/stats_*.csv, results/figures/fig_stats_monthly_share.png
"""
import sys
import pathlib
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.multicomp import pairwise_tukeyhsd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
T = ROOT / "results" / "tables"; FIG = ROOT / "results" / "figures"
RNG = np.random.default_rng(20261214)


def save(df, name, index=True):
    df.round(4).to_csv(T / f"stats_{name}.csv", index=index, encoding="utf-8-sig"); print(f"\n=== {name}"); print(df.round(3).to_string())


def yushan():
    h = pd.read_csv(ROOT / "data" / "processed" / "hourly" / "467550_hourly.csv.gz", index_col=0, parse_dates=True, low_memory=False)
    h = h[~h.index.duplicated()].asfreq("h")
    for c in ("t_air", "rh", "dpd", "wind", "pres", "rain_3h", "cloud_manual_eff"):
        h[c] = pd.to_numeric(h[c], errors="coerce")
    h["cool3"] = h["t_air"].shift(3) - h["t_air"]
    d = h[h.index.hour.isin((20, 21)) & (h.index.year >= 2008) & (h.index.year <= 2021)].dropna(subset=["cloud_manual_eff"]).copy()
    d["y"] = d.cloud_manual_eff <= 2; d["year"], d["month"] = d.index.year, d.index.month
    return d


def descriptive(d):
    names = {"t_air": "氣溫 (°C)", "rh": "相對濕度 (%)", "dpd": "露點差 (°C)", "wind": "風速 (m/s)", "pres": "氣壓 (hPa)",
             "rain_3h": "前3小時雨量 (mm)", "cloud_manual_eff": "人工雲量 (0-10)"}
    rows = []
    for c, lab in names.items():
        x = d[c].dropna()
        rows.append(dict(variable=lab, n=len(x), mean=x.mean(), sd=x.std(), median=x.median(), min=x.min(), max=x.max(),
                         mean_clear=d.loc[d.y, c].mean(), sd_clear=d.loc[d.y, c].std(), mean_notclear=d.loc[~d.y, c].mean(), sd_notclear=d.loc[~d.y, c].std()))
    save(pd.DataFrame(rows).set_index("variable"), "descriptive_yushan")
    print("n", len(d), "clear", d.y.mean().round(3), "n_clear", int(d.y.sum()))


def ttests(d):
    rows = []
    for c, lab in (("dpd", "露點差 (°C)"), ("rh", "相對濕度 (%)"), ("t_air", "氣溫 (°C)"), ("cool3", "前3小時降溫 (°C)"), ("wind", "風速 (m/s)")):
        a, b = d.loc[d.y, c].dropna(), d.loc[~d.y, c].dropna()
        sp = np.sqrt(((len(a) - 1) * a.var() + (len(b) - 1) * b.var()) / (len(a) + len(b) - 2))
        yr = d.groupby(["year", "y"])[c].mean().unstack("y")
        t, p = stats.ttest_rel(yr[True], yr[False])
        tw, pw = stats.ttest_ind(a, b, equal_var=False)
        diff = yr[True] - yr[False]
        rows.append(dict(variable=lab, mean_clear=a.mean(), mean_notclear=b.mean(), diff=a.mean() - b.mean(), cohen_d=(a.mean() - b.mean()) / sp,
                         yearly_diff_mean=diff.mean(), yearly_diff_min=diff.min(), yearly_diff_max=diff.max(), paired_t=t, df=len(yr) - 1, p=p,
                         welch_t_hourly=tw, welch_p_hourly=pw))
    save(pd.DataFrame(rows).set_index("variable"), "ttest_clear_vs_notclear")


def anova(cells, name):
    """cells: DataFrame year, month, share"""
    groups = [g.share.values for _, g in cells.groupby("month")]
    f, p = stats.f_oneway(*groups); h, pk = stats.kruskal(*groups)
    k = len(groups); n = len(cells)
    ssb = sum(len(g) * (g.mean() - cells.share.mean()) ** 2 for g in groups); sst = ((cells.share - cells.share.mean()) ** 2).sum()
    out = pd.DataFrame([dict(test=name, n_cells=n, k=k, df_between=k - 1, df_within=n - k, F=f, p=p, eta2=ssb / sst, kruskal_H=h, kruskal_p=pk)]).set_index("test")
    mm = cells.groupby("month").share.agg(["mean", "std", "count"])
    return out, mm


def hehuan_cells():
    import prereview_checks as P
    d = P.hehuan()
    x = d.join(P.B.load_bt("C0H9C0")[["bt5"]], how="inner"); x["bt5"] = x.bt5.astype(bool); x["both"] = x.rule & x.bt5
    ev = P.evening(x[x.year <= 2024], ["rule", "bt5", "both"])
    c = ev.groupby(["year", "month"]).agg(share=("both", "mean"), n=("both", "size")).reset_index()
    return c[c.n >= 10], ev


def nse(o, p):
    return 1 - ((p - o) ** 2).sum() / ((o - o.mean()) ** 2).sum()


def regression():
    o = pd.read_csv(T / "ml_yushan_oof.csv.gz", parse_dates=["time"])
    labs = {"RULE": "露點差判定規則", "LRx": "多變數邏輯迴歸", "RF": "隨機森林", "HGB": "梯度提升樹"}
    g = o.groupby(["year", "month"]); obs = g.y.mean(); cnt = g.size()
    keep = cnt >= 20
    rows = []; cell = pd.DataFrame({"obs": obs, "n": cnt})
    for m, lab in labs.items():
        pr = g[m].mean(); cell[m] = pr
        a, b = obs[keep], pr[keep]
        lr = stats.linregress(b, a)
        r = dict(model=lab, n_months=int(keep.sum()), slope=lr.slope, intercept=lr.intercept, r2=lr.rvalue ** 2, p=lr.pvalue, nse=nse(a, b), rmse=np.sqrt(((a - b) ** 2).mean()),
                 bias=(b - a).mean())
        if m != "RULE":
            ps = g[m + "_s"].mean()[keep]; r["nse_prob_mean"] = nse(a, ps); r["bias_prob_mean"] = (ps - a).mean()
            y = o.y.astype(float); s = o[m + "_s"]; r["brier_skill_hourly"] = 1 - ((s - y) ** 2).mean() / ((y - y.mean()) ** 2).mean()
        yb = o.y.astype(float); r["nse_hourly_binary"] = 1 - ((o[m].astype(float) - yb) ** 2).mean() / ((yb - yb.mean()) ** 2).mean()
        rows.append(r)
    res = pd.DataFrame(rows).set_index("model")
    # year-block bootstrap of monthly NSE difference vs RULE
    yrs = sorted(o.year.unique()); c2 = cell[keep].reset_index()
    parts = {y: c2[c2.year == y] for y in yrs}; diffs = {m: [] for m in ("LRx", "RF", "HGB")}
    for _ in range(2000):
        s = pd.concat([parts[y] for y in RNG.choice(yrs, len(yrs))])
        base = nse(s.obs, s.RULE)
        for m in diffs:
            diffs[m].append(nse(s.obs, s[m]) - base)
    for m, lab in labs.items():
        if m in diffs:
            res.loc[lab, "dnse_vs_rule"] = np.mean(diffs[m]); res.loc[lab, "dnse_lo"], res.loc[lab, "dnse_hi"] = np.percentile(diffs[m], [2.5, 97.5])
    save(res, "monthly_share_regression")
    cell.reset_index().round(4).to_csv(T / "stats_monthly_share_cells.csv", index=False, encoding="utf-8-sig")
    # figure: observed vs predicted monthly share, rule and RF
    fig, axs = plt.subplots(1, 2, figsize=(7.2, 3.3), dpi=220, sharey=True)
    short = {"RULE": "規則", "RF": "隨機森林"}
    for ax, m in zip(axs, ("RULE", "RF")):
        a, b = obs[keep], cell.loc[keep, m]; lr = stats.linregress(b, a)
        ax.scatter(b, a, s=9, color="#3b6ea5", alpha=.7, linewidths=0)
        xx = np.array([0, 1]); ax.plot(xx, xx, color="#888888", lw=.8, ls="--", label="完全相符")
        ax.plot(xx, lr.intercept + lr.slope * xx, color="#c0392b", lw=1.2, label="迴歸線")
        ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.set_aspect("equal"); ax.set_xlabel(f"{short[m]}判晴的比例")
        ax.set_title(f"{short[m]}（$R^2$ = {lr.rvalue ** 2:.2f}，NSE = {nse(a, b):.2f}）", fontsize=9)
        ax.spines[["top", "right"]].set_visible(False)
    axs[0].set_ylabel("人工觀測晴的比例"); axs[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout(); fig.savefig(FIG / "fig_stats_monthly_share.png"); plt.close(fig)


def main():
    d = yushan()
    descriptive(d); ttests(d)
    yc = d.groupby(["year", "month"]).agg(share=("y", "mean"), n=("y", "size")).reset_index(); yc = yc[yc.n >= 20]
    a1, m1 = anova(yc, "玉山人工觀測晴的比例（2008到2021年）")
    hc, ev = hehuan_cells()
    a2, m2 = anova(hc, "合歡山傍晚地面與衛星都判晴的比例（2015年7月到2024年）")
    save(pd.concat([a1, a2]), "anova_month")
    save(pd.concat({"yushan": m1, "hehuan": m2}), "anova_month_means")
    tk = pairwise_tukeyhsd(hc.share, hc.month)
    tkd = pd.DataFrame(tk._results_table.data[1:], columns=tk._results_table.data[0]); save(tkd, "tukey_hehuan", index=False)
    tk1 = pairwise_tukeyhsd(yc.share, yc.month)
    save(pd.DataFrame(tk1._results_table.data[1:], columns=tk1._results_table.data[0]), "tukey_yushan", index=False)
    regression()


if __name__ == "__main__":
    main()
