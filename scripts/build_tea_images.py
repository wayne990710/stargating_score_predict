# -*- coding: utf-8 -*-
"""阿里山茶園縮時相機（兩臺，每 5 分鐘一張）-> 每張影像的拍攝時間與亮度統計。

影像留在雲端硬碟，透過 Google Drive 電腦版的串流磁碟讀取，只把統計量寫成 CSV，不存原圖。
原始資料只能自己保留（見 CLAUDE.md），輸出放在 repo 之外的 TEA_DIR/processed。

步驟
  index  : 列出每個子資料夾的檔名與檔案大小（不下載），讀每個子資料夾第一張與最後一張的 EXIF 時間，
           以 5 分鐘等間隔內插出每張的預估時間。頭尾時間差與張數對不上的子資料夾，改成每 50 張讀一次。
  stats  : 依預估時間挑夜間影像，完整讀取後記錄 EXIF 的實際拍攝時間與亮度統計。可中斷後續跑。

用法
  python scripts/build_tea_images.py index
  python scripts/build_tea_images.py stats --cam ShiZhuo --step 10      # 20:00 到 04:55 每 10 分鐘
  python scripts/build_tea_images.py stats --cam DingBenZi --step 60    # 只取整點
  python scripts/build_tea_images.py dusk --cam ShiZhuo                 # 檢查相機時鐘用的黃昏影像
"""
import argparse
import io
import os
import pathlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")

TEA_DIR = pathlib.Path(os.environ.get("TEA_DIR", "D:/alishan_tea_raw"))
OUT = TEA_DIR / "processed"
def _drive():
    """共用資料夾在 Google Drive 電腦版串流磁碟上的位置。可用環境變數 TEA_DRIVE 指定。"""
    if os.environ.get("TEA_DRIVE"):
        return pathlib.Path(os.environ["TEA_DRIVE"])
    hits = sorted(pathlib.Path("G:/My Drive").glob("阿里山山石園*"))
    if not hits:
        raise SystemExit("找不到影像資料夾，請設定環境變數 TEA_DRIVE")
    return hits[0]


DRIVE = _drive()
CAMS = {"ShiZhuo": "SY_Mt.ShiZhuo_tlv", "DingBenZi": "SY_Mt.DingBenZi_tlv"}
WORKERS = 48


def exif_time(b):
    im = Image.open(io.BytesIO(b))
    t = im.getexif().get_ifd(0x8769).get(36867) or im.getexif().get(306)
    return pd.to_datetime(t, format="%Y:%m:%d %H:%M:%S", errors="coerce")


def head_time(path):
    for _ in range(3):
        try:
            with open(path, "rb") as fh:
                return exif_time(fh.read(65536))
        except Exception:
            time.sleep(2)
    return pd.NaT


def build_index():
    rows = []
    for cam, top in CAMS.items():
        for batch in sorted(os.listdir(DRIVE / top)):
            bdir = DRIVE / top / batch
            if not bdir.is_dir():
                continue
            for sub in sorted(os.listdir(bdir)):
                sdir = bdir / sub
                if not sdir.is_dir():
                    continue
                for e in os.scandir(sdir):
                    if e.name.upper().endswith(".JPG"):
                        rows.append((cam, batch, sub, e.name, e.stat().st_size))
    df = pd.DataFrame(rows, columns=["cam", "batch", "sub", "name", "size"])
    df["seq"] = df.name.str[4:8].astype(int)
    df = df.sort_values(["cam", "batch", "sub", "seq"]).reset_index(drop=True)
    df["path"] = [str(DRIVE / CAMS[c] / b / s / n) for c, b, s, n in zip(df.cam, df.batch, df["sub"], df.name)]
    print("影像總數", len(df), "總大小 GB", round(df["size"].sum() / 1e9, 1))
    print(df.groupby("cam")["size"].agg(["size", "sum"]))

    # 每個子資料夾的頭尾當錨點
    grp = df.groupby(["cam", "batch", "sub"], sort=False)
    anchors = sorted(set(grp.head(1).index) | set(grp.tail(1).index))
    with ThreadPoolExecutor(WORKERS) as ex:
        t = list(ex.map(head_time, df.loc[anchors, "path"]))
    df["t_anchor"] = pd.NaT
    df.loc[anchors, "t_anchor"] = t

    # 檢查每個子資料夾是否等間隔，不是的話加密錨點
    need = []
    for key, g in grp:
        t0, t1 = g.t_anchor.iloc[0], g.t_anchor.iloc[-1]
        ok = pd.notna(t0) and pd.notna(t1) and abs((t1 - t0).total_seconds() - (len(g) - 1) * 300) <= 30
        if not ok:
            need += list(g.index[::50])
    need = sorted(set(need) - set(anchors))
    print("頭尾對不上的子資料夾需要加密錨點，額外讀取", len(need), "張")
    with ThreadPoolExecutor(WORKERS) as ex:
        t = list(ex.map(head_time, df.loc[need, "path"]))
    df.loc[need, "t_anchor"] = t

    # 內插：以最近的前一個錨點加上 5 分鐘 × 張數差
    est = []
    for key, g in df.groupby(["cam", "batch", "sub"], sort=False):
        a = g.t_anchor.ffill()
        pos = np.arange(len(g))
        apos = pd.Series(np.where(g.t_anchor.notna(), pos, np.nan), index=g.index).ffill()
        e = a + pd.to_timedelta((pos - apos.values) * 300, unit="s")
        est.append(e)
    df["t_est"] = pd.concat(est)
    OUT.mkdir(parents=True, exist_ok=True)
    df.drop(columns=["path"]).to_csv(OUT / "tea_image_index.csv.gz", index=False, encoding="utf-8-sig")
    s = df.groupby(["cam", "batch"]).agg(n=("name", "size"), start=("t_est", "min"), end=("t_est", "max"),
                                          gb=("size", lambda x: round(x.sum() / 1e9, 1)))
    print(s.to_string())


def image_stats(path):
    for attempt in range(4):
        try:
            with open(path, "rb") as fh:
                b = fh.read()
            im = Image.open(io.BytesIO(b))
            sub = im.getexif().get_ifd(0x8769)
            t = sub.get(36867)
            exp, iso = sub.get(33434), sub.get(34855)
            W, H = im.size
            im.draft("RGB", (W // 8, H // 8))
            a = np.asarray(im.convert("RGB")).astype(np.float32)
            body = a[: int(a.shape[0] * 0.9)]          # 去掉底部的資訊列
            g = body.mean(axis=2)
            h, w = g.shape
            return dict(time=t, exp=float(exp) if exp else np.nan, iso=iso, W=W, H=H,
                        mean=g.mean(), med=float(np.median(g)), p10=float(np.percentile(g, 10)),
                        p90=float(np.percentile(g, 90)), sd=g.std(),
                        center=g[h // 4: 3 * h // 4, w // 4: 3 * w // 4].mean(), top=g[: h // 3].mean(),
                        sat=float((body.max(axis=2) - body.min(axis=2)).mean()), err="")
        except Exception as e:      # 串流偶爾逾時，重試
            err = repr(e)[:80]
            time.sleep(3 * (attempt + 1))
    return dict(err=err)


def run_stats(cam, step, h0, h1, dusk=False):
    idx = pd.read_csv(OUT / "tea_image_index.csv.gz", parse_dates=["t_est"])
    d = idx[idx.cam == cam].copy()
    hr = d.t_est.dt.hour
    if dusk:
        # 檢查相機時鐘用：每個批次挑第 3 天與中間那一天，16:30 到 19:30 每 5 分鐘一張
        day = d.t_est.dt.normalize()
        keep = []
        for b, g in d.groupby("batch"):
            days = sorted(day[g.index].unique())
            if len(days) >= 5:
                keep += [(b, days[2]), (b, days[len(days) // 2])]
        mins = hr * 60 + d.t_est.dt.minute
        sel = pd.Series([k in set(keep) for k in zip(d.batch, day)], index=d.index)
        d = d[sel & (mins >= 16 * 60 + 30) & (mins <= 19 * 60 + 30)]
        out = OUT / f"tea_image_dusk_{cam}.csv"
    else:
        night = (hr >= h0) | (hr < h1)
        # 預估時間可能差幾秒，四捨五入到 5 分鐘後再挑
        m = d.t_est.dt.round("5min").dt.minute
        d = d[night & (m % step == 0)]
        out = OUT / f"tea_image_stats_{cam}.csv"
    done = set()
    if out.exists():
        prev = pd.read_csv(out)
        done = set(zip(prev.batch, prev["sub"], prev.name))
    todo = d[[k not in done for k in zip(d.batch, d["sub"], d.name)]]
    print(cam, "夜間候選", len(d), "已完成", len(d) - len(todo), "待處理", len(todo), flush=True)
    t0 = time.time()
    CH = 960
    for i in range(0, len(todo), CH):
        part = todo.iloc[i:i + CH]
        paths = [str(DRIVE / CAMS[cam] / b / s / n) for b, s, n in zip(part.batch, part["sub"], part.name)]
        with ThreadPoolExecutor(WORKERS) as ex:
            res = list(ex.map(image_stats, paths))
        r = pd.DataFrame(res)
        r.insert(0, "name", part.name.values)
        r.insert(0, "sub", part["sub"].values)
        r.insert(0, "batch", part.batch.values)
        r["size"] = part["size"].values
        r["t_est"] = part.t_est.values
        cols = ["batch", "sub", "name", "size", "t_est", "time", "exp", "iso", "W", "H", "mean", "med",
                "p10", "p90", "sd", "center", "top", "sat", "err"]
        r = r.reindex(columns=cols)
        r.to_csv(out, mode="a", header=not out.exists(), index=False, encoding="utf-8-sig",
                 float_format="%.3f")
        el = time.time() - t0
        print(f"{i + len(part)}/{len(todo)}  {el / 60:.1f} 分  失敗 {int((r.err.fillna('') != '').sum())}", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["index", "stats", "dusk"])
    ap.add_argument("--cam", default="ShiZhuo")
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--h0", type=int, default=20)
    ap.add_argument("--h1", type=int, default=5)
    a = ap.parse_args()
    if a.cmd == "index":
        build_index()
    elif a.cmd == "dusk":
        run_stats(a.cam, a.step, a.h0, a.h1, dusk=True)
    else:
        run_stats(a.cam, a.step, a.h0, a.h1)
