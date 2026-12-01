# -*- coding: utf-8 -*-
"""Week 11: does machine learning with more automatic-station variables beat the dew-point-depression rule,
and does it overfit when only one station (Yushan) has a night cloud truth?

Truth   : Yushan 467550 manual cloud at 20/21 LST, 2008-2021, clear = cloud <= 2 (same sample as the rule, n ~ 10,185).
Features: only what the Hehuanshan automatic station also records (gust left out: 52 % complete there).
          level  : dpd, rh, t_anom (t minus station-month mean), p_anom (pressure minus station-month mean), wind, wind_dir sin/cos,
                   rain_3h, rain_6h
          trend  : 3-h change of t, dpd, rh, pressure; 24-h pressure change; cooling since the 12-h maximum temperature
          season : month sin/cos
Models  : RULE  dpd >= Youden threshold and no rain in 3 h (the published rule)
          LR5   logistic regression on rh, dpd, t_air, rain flag, wind (the earlier model)
          LRx   logistic regression on all features
          RF    random forest (Li et al., 2022 used a random forest for fog)
          HGB   histogram gradient boosting
CV      : leave-one-year-out (outer). Probability threshold for each outer fold chosen by Youden J on inner
          leave-one-year-out predictions of the training years only (never on the held-out year).
Overfit : (1) in-sample vs out-of-fold AUC, (2) year-block bootstrap CI of kappa / AUC differences vs RULE,
          (3) Yushan-trained models applied unchanged to Alishan, Anbu, Taipei (ranking only: within-month AUC).
Humid   : rain-free hours with RH >= 98 %, where the rule can never say clear.
Outputs : results/tables/ml_*.csv, results/figures/fig_ml_*.png
"""
import sys
import pathlib
import warnings

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import roc_auc_score
from sklearn.inspection import permutation_importance
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from hehuan import validate as V   # noqa: E402

T = ROOT / "results" / "tables"; FIG = ROOT / "results" / "figures"
HOURLY = ROOT / "data" / "processed" / "hourly"
TRUTH_HOURS = (20, 21)
FEAT = ["dpd", "rh", "t_anom", "p_anom", "wind", "wd_sin", "wd_cos", "rain_3h", "rain_6h",
        "dt3", "ddpd3", "drh3", "dp3", "dp24", "cool12", "m_sin", "m_cos"]
LR5 = ["rh", "dpd", "t_air", "rain3_flag", "wind"]
RNG = np.random.default_rng(20261201)


def features(stn):
    h = pd.read_csv(HOURLY / f"{stn}_hourly.csv.gz", index_col=0, parse_dates=True, low_memory=False)
    h = h[~h.index.duplicated()].asfreq("h")
    f = pd.DataFrame(index=h.index)
    for c in ("dpd", "rh", "t_air", "wind", "rain_3h", "rain_6h", "cloud_manual_eff", "rain_3h_known"):
        f[c] = pd.to_numeric(h[c], errors="coerce")
    mon = h.index.month
    f["t_anom"] = h["t_air"] - h.groupby(mon)["t_air"].transform("mean")
    f["p_anom"] = h["pres"] - h.groupby(mon)["pres"].transform("mean")
    wd = np.deg2rad(pd.to_numeric(h["wind_dir"], errors="coerce"))
    f["wd_sin"], f["wd_cos"] = np.sin(wd), np.cos(wd)
    f["dt3"] = h["t_air"] - h["t_air"].shift(3)
    f["ddpd3"] = h["dpd"] - h["dpd"].shift(3)
    f["drh3"] = h["rh"] - h["rh"].shift(3)
    f["dp3"] = h["pres"] - h["pres"].shift(3)
    f["dp24"] = h["pres"] - h["pres"].shift(24)
    f["cool12"] = h["t_air"] - h["t_air"].rolling(12, min_periods=8).max()
    f["m_sin"], f["m_cos"] = np.sin(2 * np.pi * mon / 12), np.cos(2 * np.pi * mon / 12)
    d = f[f.index.hour.isin(TRUTH_HOURS)].dropna(subset=["cloud_manual_eff"]).copy()
    d["y"] = d["cloud_manual_eff"] <= 2
    d["rain3_flag"] = np.where(d["rain_3h_known"].astype(bool), (d["rain_3h"] > 0).astype(float), np.nan)
    d["no_rain3"] = d["rain_3h_known"].astype(bool) & (d["rain_3h"] == 0)
    d["year"], d["month"] = d.index.year, d.index.month
    return d


def make(name):
    if name == "LR5":
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")), LR5
    if name == "LRx":
        return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")), FEAT
    if name == "RF":
        return make_pipeline(SimpleImputer(strategy="median"), RandomForestClassifier(n_estimators=300, min_samples_leaf=20, max_features="sqrt",
                                                                                      class_weight="balanced", n_jobs=-1, random_state=0)), FEAT
    if name == "HGB":
        return HistGradientBoostingClassifier(learning_rate=0.05, max_iter=300, min_samples_leaf=40, l2_regularization=1.0,
                                              class_weight="balanced", random_state=0), FEAT
    raise ValueError(name)


MODELS = ["LR5", "LRx", "RF", "HGB"]


def rule_score(d):
    """ranking score of the rule: dpd, with rainy hours pushed to the bottom"""
    return np.where(d["no_rain3"], d["dpd"], -99.0)


def inner_threshold(train, name):
    """Youden threshold from inner leave-one-year-out predictions of the training years"""
    oof = pd.Series(np.nan, index=train.index)
    for y in sorted(train.year.unique()):
        tr, te = train[train.year != y], train[train.year == y]
        m, cols = make(name)
        m.fit(tr[cols], tr["y"])
        oof[te.index] = m.predict_proba(te[cols])[:, 1]
    t, _ = V.youden_threshold(oof, train["y"], "ge")
    return t


def within_month_auc(y, s, month):
    num = den = 0.0
    for _, g in pd.DataFrame({"y": y, "s": s, "m": month}).dropna().groupby("m"):
        if g.y.nunique() == 2:
            num += roc_auc_score(g.y, g.s) * len(g); den += len(g)
    return num / den if den else np.nan


def main():
    d = features("467550")
    d = d[d.year <= 2021]
    print(f"Yushan truth hours {len(d)}, clear share {d.y.mean():.3f}")
    oof = pd.DataFrame(index=d.index); oof["y"] = d["y"]; oof["year"] = d["year"]; oof["month"] = d["month"]
    oof["rh"], oof["no_rain3"] = d["rh"], d["no_rain3"]
    train_auc, imp_rows, th_rows = [], [], []
    for y in sorted(d.year.unique()):
        tr, te = d[d.year != y], d[d.year == y]
        # rule
        t, _ = V.youden_threshold(tr["dpd"], tr["y"], "ge")
        oof.loc[te.index, "RULE"] = ((te["dpd"] >= t) & te["no_rain3"]).astype(float)
        oof.loc[te.index, "RULE_s"] = rule_score(te)
        th_rows.append(dict(year=y, model="RULE", threshold=t))
        for name in MODELS:
            m, cols = make(name)
            m.fit(tr[cols], tr["y"])
            p = m.predict_proba(te[cols])[:, 1]
            thr = inner_threshold(tr, name)
            oof.loc[te.index, name + "_s"] = p
            oof.loc[te.index, name] = (p >= thr).astype(float)
            train_auc.append(dict(year=y, model=name, train_auc=roc_auc_score(tr["y"], m.predict_proba(tr[cols])[:, 1])))
            th_rows.append(dict(year=y, model=name, threshold=thr))
            if name == "HGB":
                pi = permutation_importance(m, te[cols], te["y"], scoring="roc_auc", n_repeats=5, random_state=0)
                imp_rows += [dict(year=y, feature=c, drop_auc=v) for c, v in zip(cols, pi.importances_mean)]
        print("fold", y, "done", flush=True)
    oof.to_csv(T / "ml_yushan_oof.csv.gz")
    # pooled metrics
    rows = []
    for name in ["RULE"] + MODELS:
        met = V.metrics(oof["y"], oof[name].astype(bool))
        s = oof[name + "_s"]
        met.update(auc=roc_auc_score(oof["y"], s), auc_within_month=within_month_auc(oof["y"], s, oof["month"]))
        per_year = [V.kappa(g["y"], g[name].astype(bool)) for _, g in oof.groupby("year")]
        met.update(kappa_year_min=np.min(per_year), kappa_year_max=np.max(per_year))
        ta = [r["train_auc"] for r in train_auc if r["model"] == name]
        met.update(train_auc=np.mean(ta) if ta else np.nan)
        rows.append(dict(model=name, **met))
    pooled = pd.DataFrame(rows)
    pooled["auc_gap_train_minus_oof"] = pooled["train_auc"] - pooled["auc"]
    pooled.round(3).to_csv(T / "ml_yushan_pooled.csv", index=False)
    print(pooled[["model", "n", "pred_rate", "precision", "recall", "f1", "kappa", "auc", "auc_within_month", "train_auc", "kappa_year_min", "kappa_year_max"]].round(3).to_string())
    # year-block bootstrap of differences vs RULE
    years = oof.year.unique(); groups = {y: g for y, g in oof.groupby("year")}
    boot = {n: {"dkappa": [], "dauc": []} for n in MODELS}
    for _ in range(2000):
        g = pd.concat([groups[y] for y in RNG.choice(years, len(years))])
        kr = V.kappa(g["y"], g["RULE"].astype(bool)); ar = roc_auc_score(g["y"], g["RULE_s"])
        for n in MODELS:
            boot[n]["dkappa"].append(V.kappa(g["y"], g[n].astype(bool)) - kr)
            boot[n]["dauc"].append(roc_auc_score(g["y"], g[n + "_s"]) - ar)
    bt = pd.DataFrame([dict(model=n, stat=k, mean=np.mean(v), lo=np.percentile(v, 2.5), hi=np.percentile(v, 97.5))
                       for n in MODELS for k, v in boot[n].items()])
    bt.round(3).to_csv(T / "ml_yushan_vs_rule_bootstrap.csv", index=False)
    print(bt.round(3).to_string())
    # humid subset: rain-free, RH >= 98 %
    hum = oof[(oof.rh >= 98) & oof.no_rain3]
    hrows = []
    for name in ["RULE"] + MODELS:
        p = hum[name].astype(bool); y = hum["y"]
        hrows.append(dict(model=name, n=len(hum), obs_clear=y.mean(), pred_clear=p.mean(), hits=int((p & y).sum()),
                          precision=(p & y).sum() / p.sum() if p.sum() else np.nan, recall=(p & y).sum() / y.sum() if y.sum() else np.nan,
                          auc=roc_auc_score(y, hum[name + "_s"]) if name != "RULE" and y.nunique() == 2 else np.nan))
    hm = pd.DataFrame(hrows); hm.round(3).to_csv(T / "ml_yushan_humid_subset.csv", index=False)
    print(hm.round(3).to_string())
    # permutation importance
    imp = pd.DataFrame(imp_rows).groupby("feature")["drop_auc"].agg(["mean", "std"]).sort_values("mean", ascending=False)
    imp.round(4).to_csv(T / "ml_yushan_hgb_importance.csv")
    print(imp.round(4).to_string())
    pd.DataFrame(th_rows).round(3).to_csv(T / "ml_yushan_thresholds.csv", index=False)
    # transfer: train on all Yushan years, apply unchanged elsewhere (ranking only)
    trows = []
    fitted = {n: make(n) for n in MODELS}
    for n, (m, cols) in fitted.items():
        m.fit(d[cols], d["y"])
    for stn, label in (("467530", "阿里山"), ("466910", "鞍部"), ("466920", "臺北")):
        e = features(stn)
        e = e[e.year <= (2017 if stn == "466920" else 2021)]
        r = dict(station=stn, name=label, n=len(e), obs_clear=e.y.mean(),
                 RULE_auc_within_month=within_month_auc(e["y"], rule_score(e), e["month"]))
        for n, (m, cols) in fitted.items():
            s = m.predict_proba(e[cols])[:, 1]
            r[n + "_auc_within_month"] = within_month_auc(e["y"], s, e["month"])
            r[n + "_mean_prob"] = s.mean()
        trows.append(r)
    tr = pd.DataFrame(trows); tr.round(3).to_csv(T / "ml_transfer_from_yushan.csv", index=False)
    print(tr.round(3).to_string())
    # figure: AUC in-sample vs out-of-fold, and transfer
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
    pp = pooled.set_index("model")
    x = np.arange(len(pp))
    ax[0].bar(x - 0.2, pp["train_auc"].fillna(0), 0.4, label="訓練年份（樣本內）", color="#bbb")
    ax[0].bar(x + 0.2, pp["auc"], 0.4, label="留出年份（樣本外）", color="#2b6cb0")
    ax[0].set_xticks(x, pp.index); ax[0].set_ylim(0.75, 1.0); ax[0].set_ylabel("AUC"); ax[0].legend(fontsize=8)
    ax[0].set_title("玉山 20、21 時：樣本內與樣本外 AUC")
    cols = ["RULE"] + MODELS
    for i, row in tr.iterrows():
        ax[1].plot(cols, [row[c + "_auc_within_month"] for c in cols], marker="o", label=row["name"])
    ax[1].set_ylabel("同月內 AUC"); ax[1].set_title("玉山訓練的模型直接用在其他測站"); ax[1].legend(fontsize=8)
    fig.tight_layout(); fig.savefig(FIG / "fig_ml_overfit_transfer.png", dpi=130); plt.close(fig)


if __name__ == "__main__":
    main()
