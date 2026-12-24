# -*- coding: utf-8 -*-
"""茶園（1,463 m）夜間影像判定的霧 vs. 同點位氣象站的露點差（docs/DECISIONS.md D30，標準在比對之前寫定）。

A 露點差能不能判斷在不在雲霧裡      B 接近飽和時真的有霧的比例
C 持續時數（D24 的模型乙）有沒有幫助  D 氣象署測站訓練的機率能不能搬過來
E 各季的夜間變化
輸入在 repo 之外（TEA_DIR/processed），輸出只有彙整統計：results/tables/tea_fog_*.csv
"""
import os
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from hehuan import clean, config as C, validate as V  # noqa: E402
import himawari_check as H  # noqa: E402
import in_cloud_prob as ICP  # noqa: E402
import scope_check as S  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
TEA_DIR = pathlib.Path(os.environ.get("TEA_DIR", "D:/alishan_tea_raw"))
P = TEA_DIR / "processed"
T = C.RESULTS / "tables"
RNG = np.random.default_rng(20261224)
FOG_T = 0.74
FIXED = (0.74, 1.75, 2.21)


def save(df, name):
    df.round(3).to_csv(T / f"tea_fog_{name}.csv", index=False, encoding="utf-8-sig")
    print(f"\n=== {name}")
    print(df.round(3).to_string())


def season(m):
    return np.select([np.isin(m, [10, 11, 12, 1, 2, 3]), np.isin(m, [4, 5])], ["冬半年", "4 到 5 月"], "夏半年")


def station():
    w = pd.read_csv(P / "sy_5min.csv.gz", index_col=0, parse_dates=True)
    bad = ~w.rh.between(0, 105) | ~w.t_air.between(-10, 40)
    print("氣象站 5 分鐘紀錄", len(w), "超出合理範圍剔除", int(bad.sum()))
    w = w[~bad]
    w = w[~w.index.duplicated()].asfreq("5min")
    w["rh_raw"] = w.rh
    w["rh"] = w.rh.clip(upper=100)
    w["dpd"] = w.t_air - clean.magnus_dewpoint(w.t_air, w.rh)
    w.loc[w.t_air.isna() | w.rh.isna(), "dpd"] = np.nan
    w["rain30"] = w.precip.rolling(6, min_periods=6).sum()          # 前 30 分鐘（含當下）
    w["rain3h"] = w.precip.rolling(36, min_periods=30).sum()
    w["wind10"] = w.wind.rolling(2, min_periods=1).mean()
    hourly = w.dpd[w.index.minute == 0]
    near = (hourly < FOG_T).astype(float).where(hourly.notna())
    w["sat6"] = (near.shift(1).rolling(6, min_periods=4).mean() * 6).reindex(w.index)
    return w


def paired(w, cam="ShiZhuo"):
    lab = pd.read_csv(P / "tea_fog_labels.csv.gz", parse_dates=["time"])
    lab = lab[lab.cam == cam].copy()
    lab["t5"] = lab.time.dt.round("5min")
    lab = lab.drop_duplicates("t5").set_index("t5").sort_index()
    d = lab.join(w[["t_air", "rh", "rh_raw", "dpd", "rain30", "rain3h", "wind10", "sat6", "precip"]], how="left")
    n0 = len(d)
    d = d.dropna(subset=["dpd", "rain30"])
    print(cam, "影像", n0, "配到氣象站紀錄", len(d))
    d["hour"], d["month"] = d.index.hour, d.index.month
    d["yr"] = (d.index + pd.DateOffset(months=2)).year          # 11 月到隔年 10 月算同一年
    d["week"] = d.index.to_period("W").astype(str)
    d["season"] = season(d.month)
    d["dry30"] = d.rain30 == 0
    d["wet3"] = (d.rain3h > 0).astype(float)
    d["wind"] = d.wind10
    return d


def ci(d, fn, n=1000):
    d = d.reset_index(drop=True)            # 以位置取列，比逐次 concat 快很多
    parts = [g.to_numpy() for _, g in pd.Series(np.arange(len(d))).groupby(d.week.to_numpy())]
    v = [fn(d.iloc[np.concatenate([parts[i] for i in RNG.integers(0, len(parts), len(parts))])]) for _ in range(n)]
    return np.nanpercentile(v, [2.5, 97.5])


def youden(y, s):
    """露點差小於門檻判為有霧，回傳 Youden J 最大的門檻。"""
    best, bt = -1, np.nan
    y = np.asarray(y, bool)
    for t in np.arange(0.05, 6.01, 0.05):
        p = np.asarray(s) < t
        j = (p & y).sum() / max(y.sum(), 1) - (p & ~y).sum() / max((~y).sum(), 1)
        if j > best:
            best, bt = j, t
    return bt


def verdict(k):
    return "可以判斷" if k >= .6 else ("部分可以" if k >= .4 else "不行")


def part_a(sets):
    rows = []
    for tag, d, col in sets:
        y = d[col]
        pred = pd.Series(False, index=d.index)
        ths = []
        for yr in sorted(d.yr.unique()):
            te = d.yr == yr
            t = youden(y[~te], d.dpd[~te])
            ths.append(t)
            pred[te] = d.dpd[te] < t
        z = d.assign(y=y, p=pred)
        lo, hi = ci(z, lambda x: V.kappa(x.y, x.p))
        alo, ahi = ci(z, lambda x: H.auc(x.y, -x.dpd), 500)
        k = V.kappa(y, pred)
        rows.append(dict(set=tag, rule="留一年選門檻", threshold=f"{min(ths):.2f} 到 {max(ths):.2f}", n=len(d), fog=y.mean(),
                         auc=H.auc(y, -d.dpd), auc_lo=alo, auc_hi=ahi, kappa=k, kappa_lo=lo, kappa_hi=hi,
                         hit=(pred & y).sum() / y.sum(), false_alarm=(pred & ~y).sum() / (~y).sum(),
                         precision=(pred & y).sum() / max(pred.sum(), 1), verdict=verdict(k)))
        for t in FIXED:
            p = d.dpd < t
            z = d.assign(y=y, p=p)
            lo, hi = ci(z, lambda x: V.kappa(x.y, x.p), 500)
            k = V.kappa(y, p)
            rows.append(dict(set=tag, rule="固定門檻", threshold=f"{t:.2f}", n=len(d), fog=y.mean(), auc=np.nan, kappa=k,
                             kappa_lo=lo, kappa_hi=hi, hit=(p & y).sum() / y.sum(), false_alarm=(p & ~y).sum() / (~y).sum(),
                             precision=(p & y).sum() / max(p.sum(), 1), verdict=verdict(k)))
    save(pd.DataFrame(rows), "A_dpd")
    # 分季
    tag, d, col = sets[0]
    rows = []
    for s, g in d.groupby("season"):
        for t in (FOG_T,):
            p = g.dpd < t
            rows.append(dict(season=s, n=len(g), fog=g[col].mean(), near_sat=p.mean(), auc=H.auc(g[col], -g.dpd),
                             kappa_0_74=V.kappa(g[col], p)))
    save(pd.DataFrame(rows), "A_by_season")


def part_b(d, col="fog"):
    rows = []
    conds = (("露點差 < 0.74°C", d.dpd < FOG_T), ("相對濕度 ≥ 98%", d.rh_raw >= 98), ("相對濕度 ≥ 99.5%", d.rh_raw >= 99.5),
             ("露點差 ≥ 0.74°C", d.dpd >= FOG_T), ("露點差 ≥ 2.21°C", d.dpd >= 2.21))
    for name, m in conds:
        for s, g in [("全部", d)] + list(d.groupby("season")):
            mm = m.loc[g.index]
            if mm.sum() < 30:
                continue
            z = g.assign(m=mm)
            lo, hi = ci(z, lambda x: x[col][x.m].mean(), 500)
            rows.append(dict(condition=name, season=s, n=int(mm.sum()), share_of_hours=mm.mean(), fog_given_cond=g[col][mm].mean(),
                             lo=lo, hi=hi, cond_given_fog=mm[g[col]].mean()))
    save(pd.DataFrame(rows), "B_near_saturation")
    bins = [0, .1, .25, .5, .74, 1, 1.5, 2.21, 3, 5, 30]
    g = d.groupby(pd.cut(d.dpd, bins, right=False))[col].agg(["size", "mean"]).reset_index()
    g.columns = ["dpd_bin", "n", "fog_share"]
    g["dpd_bin"] = g.dpd_bin.astype(str)
    save(g, "B_by_dpd_bin")


def part_cd(d, col="fog"):
    d = d.dropna(subset=["sat6", "wind", "wet3"]).copy()
    d["fog"] = d[col].astype(bool)
    rows = []
    for k, f in ICP.SETS.items():
        d[k] = np.nan
        for yr in sorted(d.yr.unique()):
            te = d.yr == yr
            d.loc[te, k] = ICP.fit(d[~te], f).predict_proba(d.loc[te, f])[:, 1]
    for k in ICP.SETS:
        g = ci(d, lambda x: H.auc(x.fog, x[k]) - H.auc(x.fog, x["甲"])) if k != "甲" else (np.nan, np.nan)
        rows.append(dict(model=k, n=len(d), fog=d.fog.mean(), auc=H.auc(d.fog, d[k]), gain=H.auc(d.fog, d[k]) - H.auc(d.fog, d["甲"]),
                         gain_lo=g[0], gain_hi=g[1], brier=((d[k] - d.fog) ** 2).mean(), p_mean=d[k].mean()))
    r = pd.DataFrame(rows)
    b = r[r.model == "乙"].iloc[0]
    r["verdict"] = "持續時數在第四個地點也有幫助" if (b.gain >= .01 and b.gain_lo > 0) else "沒有重現"
    save(r, "C_models")

    tr = []
    for stn, name in (("467550", "玉山"), ("467530", "阿里山")):
        src = ICP.features(S.manned(stn), stn).dropna(subset=["dpd", "sat6", "wind"])
        for k, f in ICP.SETS.items():
            p = pd.Series(ICP.fit(src, f).predict_proba(d[f])[:, 1], index=d.index)
            z = d.assign(p=p)
            lo, hi = ci(z, lambda x: x.p.mean() - x.fog.mean(), 500)
            sat = d.dpd < FOG_T
            tr.append(dict(train=name, model=k, auc=H.auc(d.fog, p), p_mean=p.mean(), fog=d.fog.mean(), diff=p.mean() - d.fog.mean(),
                           diff_lo=lo, diff_hi=hi, ok=abs(p.mean() - d.fog.mean()) <= .05,
                           p_when_near_sat=p[sat].mean(), fog_when_near_sat=d.fog[sat].mean()))
    save(pd.DataFrame(tr), "D_transfer")


def part_e(d, col="fog"):
    rows = []
    for (s, h), g in d.groupby(["season", "hour"]):
        lo, hi = ci(g, lambda x: x[col].mean(), 300)
        rows.append(dict(season=s, hour=h, n=len(g), fog=g[col].mean(), fog_lo=lo, fog_hi=hi, near_sat=(g.dpd < FOG_T).mean(),
                         rh_ge_98=(g.rh_raw >= 98).mean()))
    r = pd.DataFrame(rows)
    r["order"] = (r.hour - 20) % 24
    save(r.sort_values(["season", "order"]).drop(columns="order"), "E_by_hour")
    m = d.groupby("month").agg(n=(col, "size"), fog=(col, "mean"), near_sat=("dpd", lambda x: (x < FOG_T).mean())).reset_index()
    save(m, "E_by_month")
    # 從 20 時有霧到 00、04 時還有霧的比例（同一晚）
    d = d.copy()
    d["night"] = (d.index - pd.Timedelta(hours=12)).normalize()
    p = d.pivot_table(index="night", columns="hour", values=col, aggfunc="first")
    out = []
    for s, idx in pd.Series(season(p.index.month), index=p.index).groupby(lambda i: season(np.array([i.month]))[0]):
        q = p.loc[idx.index]
        for h in (0, 4):
            ok = q[20].notna() & q[h].notna()
            a = q[ok]
            out.append(dict(season=s, to_hour=h, nights=int(ok.sum()), fog_at_20=a[20].astype(bool).mean(),
                            still_fog=a[h][a[20].astype(bool)].astype(bool).mean(), new_fog=a[h][~a[20].astype(bool)].astype(bool).mean()))
    save(pd.DataFrame(out), "E_persistence")


def main():
    """主要真值是頂笨子相機的整點判定（D30 修正）。石桌相機前半夜有鏡頭起霧的假訊號，只當並列版本。"""
    w = station()
    sz = paired(w, "ShiZhuo")
    db = paired(w, "DingBenZi")
    # 整點只取 20 到 04 時（D30）。04:58 的影像會四捨五入成 05 時，夏季已有曙光，不用。
    db = db[(db.index.minute == 0) & (db.hour != 5)]
    szh = sz[(sz.index.minute == 0) & (sz.hour != 5)]
    main_set = db[db.dry30]
    print("頂笨子整點", len(db), "其中前 30 分鐘無雨", len(main_set), "有霧比例", round(main_set.fog.mean(), 3))
    j = main_set.join(szh[["fog"]].rename(columns={"fog": "fog_sz"}), how="inner")
    agree = j[j.fog == j.fog_sz]
    print("兩臺都有的整點", len(j), "判定相同", len(agree))
    late = szh[szh.dry30 & szh.hour.isin([22, 23, 0, 1, 2, 3, 4])]
    sets = [("頂笨子相機整點，前 30 分鐘無雨（主要）", main_set, "fog"), ("頂笨子相機整點，含下雨", db, "fog"),
            ("兩臺相機判定相同的整點，無雨", agree, "fog"), ("石桌相機 22 到 04 時整點，無雨", late, "fog"),
            ("石桌相機全部整點，無雨（原條文的主要版本）", szh[szh.dry30], "fog"),
            ("主要，亮度門檻 × 0.75", main_set, "fog_lo"), ("主要，亮度門檻 × 1.5", main_set, "fog_hi")]
    desc = main_set.groupby("fog").agg(n=("dpd", "size"), dpd_mean=("dpd", "mean"), dpd_median=("dpd", "median"), rh_median=("rh_raw", "median"),
                                       t_mean=("t_air", "mean"), wind_mean=("wind", "mean")).reset_index()
    save(desc, "describe")
    cov = main_set.groupby(main_set.index.to_period("M")).agg(n=("fog", "size"), fog=("fog", "mean")).reset_index()
    cov["time"] = cov.iloc[:, 0].astype(str)
    save(cov[["time", "n", "fog"]], "coverage_by_month")
    part_a(sets)
    part_b(main_set)
    part_cd(main_set)
    part_e(main_set)
    # 石桌相機鏡頭起霧的證據：兩臺相機各整點判有霧的比例
    jj = db.join(szh[["fog"]].rename(columns={"fog": "fog_sz"}), how="inner")
    h = jj.groupby("hour").agg(n=("fog", "size"), dingbenzi=("fog", "mean"), shizhuo=("fog_sz", "mean"),
                               near_sat=("dpd", lambda x: (x < FOG_T).mean())).reset_index()
    h["order"] = (h.hour - 20) % 24
    save(h.sort_values("order").drop(columns="order"), "two_cameras_by_hour")


if __name__ == "__main__":
    main()
