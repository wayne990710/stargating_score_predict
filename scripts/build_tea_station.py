# -*- coding: utf-8 -*-
"""阿里山茶園（石園站，1,463 m）氣象站的每月 5 分鐘檔 -> 一張整理好的 5 分鐘表。

原始檔由提供資料的研究室交付，只能自己保留（見 CLAUDE.md），所以原始檔與整理後的逐筆資料
都放在 repo 之外：TEA_DIR（預設 D:/alishan_tea_raw，可用環境變數 TEA_DIR 改）。
repo 只放這支程式與彙整統計。

用法：python scripts/build_tea_station.py
輸出：TEA_DIR/processed/sy_5min.csv.gz、TEA_DIR/processed/sy_coverage_by_month.csv
"""
import os
import pathlib
import re
import sys
import warnings

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
warnings.filterwarnings("ignore")

TEA_DIR = pathlib.Path(os.environ.get("TEA_DIR", "D:/alishan_tea_raw"))
SRC = TEA_DIR / "weather" / "07_ShiYuan"
OUT = TEA_DIR / "processed"

# 欄名（去掉單位後）-> 標準欄名
RENAME = {
    "Timestamps": "time", "Timestamp": "time",
    "PPFD": "ppfd", "Air Temperature": "t_air", "Relative Humidity": "rh",
    "Atmospheric Pressure": "pres_kpa", "VPD": "vpd", "Wind Direction": "wind_dir",
    "Wind Speed": "wind", "Gust Speed": "gust", "Precipitation": "precip",
    "Max Precip Rate": "precip_rate", "Wetness Level": "wetness", "Leaf Wetness": "leaf_wet_min",
    "Millivolts": "mv", "Sensor Output": "mv", "Water Content": "soil_wc",
    "Soil Temperature": "t_soil", "Logger Temperature": "t_logger", "Battery Percent": "battery",
}
KEEP = ["ppfd", "t_air", "rh", "pres_kpa", "wind_dir", "wind", "gust", "precip", "precip_rate",
        "wetness", "leaf_wet_min", "mv", "t_logger", "battery"]


def clean_name(s):
    s = str(s).strip()
    for k in sorted(RENAME, key=len, reverse=True):
        if s.endswith(k):
            return RENAME[k]
    return None


def read_sheet(path, sheet):
    raw = pd.read_excel(path, sheet_name=sheet, header=None)
    # 找出欄名列（第一欄是 Timestamps 或 Timestamp）
    hdr = next(i for i in range(6) if str(raw.iat[i, 0]).strip() in ("Timestamps", "Timestamp"))
    names = [clean_name(x) for x in raw.iloc[hdr]]
    df = raw.iloc[hdr + 1:].copy()
    cols, seen = [], set()
    for j, n in enumerate(names):
        if n is None or n in seen:
            cols.append(None)
        else:
            cols.append(n)
            seen.add(n)
    df.columns = [c if c else f"_drop{j}" for j, c in enumerate(cols)]
    df = df[[c for c in df.columns if not c.startswith("_drop")]]
    df["time"] = pd.to_datetime(df["time"], errors="coerce")
    df = df.dropna(subset=["time"])
    for c in df.columns:
        if c != "time":
            df[c] = pd.to_numeric(df[c], errors="coerce")   # '#N/A' 變成 NaN
    df["src"] = f"{path.name}|{sheet}"
    return df


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    parts = []
    for p in sorted(SRC.glob("*.xlsx")):
        if p.name.startswith("07_SY_"):        # 30 分鐘平均的總表，另外用
            continue
        xl = pd.ExcelFile(p)
        sheets = [s for s in xl.sheet_names
                  if re.match(r"^(Config \d+|Processed Data Config \d+)$", s)]
        for s in sheets:
            try:
                d = read_sheet(p, s)
            except StopIteration:
                print("略過（找不到欄名列）", p.name, s)
                continue
            parts.append(d)
            print(f"{p.name:32s} {s:26s} {len(d):6d}  {d.time.min()} ~ {d.time.max()}")
    df = pd.concat(parts, ignore_index=True)
    # 新版匯出檔的相對濕度是 0 到 1 的比例，舊版是百分比
    frac = df.groupby("src")["rh"].transform("max") <= 1.5
    df.loc[frac, "rh"] = df.loc[frac, "rh"] * 100
    df = df.sort_values(["time", "src"])
    ndup = df.duplicated("time").sum()
    # 同一時刻在兩個檔都有時，檢查數值是否一致，再留第一筆
    g = df[df.duplicated("time", keep=False)].groupby("time")
    spread = (g["t_air"].max() - g["t_air"].min()).abs()
    print(f"重複時刻 {ndup} 筆，其中氣溫不一致（差 > 0.15）的時刻 {(spread > 0.15).sum()} 個")
    df = df.drop_duplicates("time", keep="first").set_index("time")
    for c in KEEP:
        if c not in df:
            df[c] = np.nan
    df = df[KEEP + ["src"]]
    df.to_csv(OUT / "sy_5min.csv.gz", encoding="utf-8-sig")
    cov = df.groupby(df.index.to_period("M")).agg(
        n=("t_air", "size"), t_ok=("t_air", "count"), rh_ok=("rh", "count"),
        precip_ok=("precip", "count"), wind_ok=("wind", "count"),
        wet_ok=("wetness", "count"), mv_ok=("mv", "count"),
        rh_p95=("rh", lambda x: x.quantile(.95)), rh_max=("rh", "max"))
    cov["expected"] = cov.index.days_in_month * 288
    cov.to_csv(OUT / "sy_coverage_by_month.csv", encoding="utf-8-sig")
    print(cov.to_string())
    print("總筆數", len(df), df.index.min(), df.index.max())


if __name__ == "__main__":
    main()
