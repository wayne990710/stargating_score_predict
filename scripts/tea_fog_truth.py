# -*- coding: utf-8 -*-
"""茶園縮時影像的亮度 -> 夜間「有霧／沒霧」的判定（docs/DECISIONS.md D30，只看亮度，不看濕度）。

輸入（repo 之外）：TEA_DIR/processed/tea_image_stats_<相機>.csv
輸出（repo 之外）：TEA_DIR/processed/tea_fog_labels.csv.gz、抽查用的影像清單
輸出（repo）     ：results/tables/tea_truth_*.csv（只有彙整統計）
"""
import os
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from hehuan import config as C, validate as V  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
TEA_DIR = pathlib.Path(os.environ.get("TEA_DIR", "D:/alishan_tea_raw"))
P = TEA_DIR / "processed"
T = C.RESULTS / "tables"
CAMS = ("ShiZhuo", "DingBenZi")
NAME = {"ShiZhuo": "石桌相機", "DingBenZi": "頂笨子相機"}


def otsu(x, bins=256):
    """Otsu 門檻：讓兩群的群間變異最大的切點。"""
    h, e = np.histogram(x, bins=bins)
    p = h / h.sum()
    mid = (e[:-1] + e[1:]) / 2
    w0 = np.cumsum(p)
    m0 = np.cumsum(p * mid)
    mt = m0[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        var = (mt * w0 - m0) ** 2 / (w0 * (1 - w0))
    return mid[np.nanargmax(var)]


def load(cam):
    d = pd.read_csv(P / f"tea_image_stats_{cam}.csv")
    n0 = len(d)
    d = d[d.err.fillna("") == ""].copy()
    d["time"] = pd.to_datetime(d.time, format="%Y:%m:%d %H:%M:%S", errors="coerce")
    d = d.dropna(subset=["time", "mean"])
    hr = d.time.dt.hour
    d = d[(hr >= 20) | (hr < 5)]
    ir = d.sat < 1.0                       # 紅外線夜間模式是灰階
    print(NAME[cam], "讀到", n0, "張，夜間且讀取成功", len(d), "其中不是夜間模式", int((~ir).sum()))
    d = d[ir].copy()
    d["cam"] = cam
    return d


def main():
    out, rows, base_rows = [], [], []
    for cam in CAMS:
        if not (P / f"tea_image_stats_{cam}.csv").exists():
            continue
        d = load(cam)
        base = d.groupby("batch")["mean"].quantile(.10)
        ratio = base.max() / base.min()
        per_batch = ratio >= 1.5
        d["base"] = d.batch.map(base)
        d["x"] = np.log(d["mean"] / d.base) if per_batch else np.log(d["mean"])
        thr = otsu(d.x.to_numpy())
        d["fog"] = d.x >= thr
        d["fog_lo"] = d.x >= thr + np.log(0.75)
        d["fog_hi"] = d.x >= thr + np.log(1.5)
        for b, g in d.groupby("batch"):
            base_rows.append(dict(camera=NAME[cam], batch=b.replace("SY_tlv-", ""), n=len(g), base_p10=g["mean"].quantile(.1),
                                  median=g["mean"].median(), p90=g["mean"].quantile(.9), fog_share=g.fog.mean()))
        # 雙峰有多清楚：落在門檻上下 1.25 倍以內的比例
        near = (np.abs(d.x - thr) < np.log(1.25)).mean()
        rows.append(dict(camera=NAME[cam], n=len(d), base_ratio=ratio, per_batch=per_batch,
                         threshold=float(np.exp(thr)), unit="倍基準亮度" if per_batch else "亮度（0 到 255）",
                         fog_share=d.fog.mean(), fog_share_x0_75=d.fog_lo.mean(), fog_share_x1_5=d.fog_hi.mean(),
                         near_threshold_share=near))
        h, e = np.histogram(d.x, bins=40)
        pd.DataFrame(dict(camera=NAME[cam], log_x_left=e[:-1].round(3), value_left=np.exp(e[:-1]).round(2), n=h)).to_csv(
            T / f"tea_truth_hist_{cam}.csv", index=False, encoding="utf-8-sig")
        out.append(d)
    lab = pd.concat(out)
    summ = pd.DataFrame(rows)
    print(summ.round(3).to_string())
    summ.round(3).to_csv(T / "tea_truth_threshold.csv", index=False, encoding="utf-8-sig")
    bb = pd.DataFrame(base_rows)
    print(bb.round(2).to_string())
    bb.round(3).to_csv(T / "tea_truth_by_batch.csv", index=False, encoding="utf-8-sig")
    lab[["cam", "batch", "sub", "name", "time", "size", "mean", "sd", "base", "x", "fog", "fog_lo", "fog_hi"]].to_csv(
        P / "tea_fog_labels.csv.gz", index=False, encoding="utf-8-sig")

    # 兩臺相機同一整點的一致性
    if lab.cam.nunique() == 2:
        lab["t5"] = lab.time.dt.round("5min")
        a = lab[lab.cam == "ShiZhuo"].drop_duplicates("t5").set_index("t5")
        b = lab[lab.cam == "DingBenZi"].drop_duplicates("t5").set_index("t5")
        j = a.join(b, how="inner", lsuffix="_a", rsuffix="_b")
        wk = j.index.to_period("W")
        rng = np.random.default_rng(20261224)
        parts = [g for _, g in j.groupby(wk)]
        ks = []
        for _ in range(1000):
            s = pd.concat([parts[i] for i in rng.integers(0, len(parts), len(parts))])
            ks.append(V.kappa(s.fog_a, s.fog_b))
        r = dict(n=len(j), fog_shizhuo=j.fog_a.mean(), fog_dingbenzi=j.fog_b.mean(), agree=(j.fog_a == j.fog_b).mean(),
                 kappa=V.kappa(j.fog_a, j.fog_b), kappa_lo=np.percentile(ks, 2.5), kappa_hi=np.percentile(ks, 97.5),
                 only_shizhuo=(j.fog_a & ~j.fog_b).mean(), only_dingbenzi=(~j.fog_a & j.fog_b).mean())
        print("兩臺相機", {k: round(float(v), 3) for k, v in r.items()})
        pd.DataFrame([r]).round(3).to_csv(T / "tea_truth_two_cameras.csv", index=False, encoding="utf-8-sig")

    # 看圖抽查的清單：依亮度分 6 層，每層 20 張（石桌相機），固定亂數種子
    a = lab[lab.cam == "ShiZhuo"].copy()
    a["layer"] = pd.qcut(a.x.rank(method="first"), 6, labels=False)
    pick = a.groupby("layer", group_keys=False).apply(lambda g: g.sample(20, random_state=20261224))
    pick = pick.sample(frac=1, random_state=1)[["batch", "sub", "name", "time", "mean", "x", "fog", "layer"]]
    pick.to_csv(P / "tea_truth_audit_list.csv", index=False, encoding="utf-8-sig")
    print("抽查清單", len(pick))


if __name__ == "__main__":
    main()
