# -*- coding: utf-8 -*-
"""上山／觀星日期推薦。

    python scripts/recommend.py --site hehuan --start 2027-03-01 --end 2027-05-31 --only-days-off
    python scripts/recommend.py --site taipei --start 2026-10-01 --end 2026-10-31
    python scripts/recommend.py --site hehuan --start 2027-04-01 --end 2027-04-10 --nights 2

分數 = P（該日所在半月的「傍晚 20、21 時皆晴」機率） × 活動時段中無月黑暗的比例
  - P：hehuan = 合歡山觀星園（約 2,106 m），用 1 km 外的梅峰站 2,165 m 露點差代理標籤 2015–2025（暫定，D22）；
       summit = 合歡山測站 3,402 m，2011–2025（暫定，只供對照）；taipei = 人工雲量 2008–2017（直接觀測）。2026 年不用。
  - hehuan 另列「寬鬆門檻機率」（1.14 °C）與「寬鬆排名」，兩個排名都在前面的日期才算穩定。
  - 活動時段：night = 天文暮光結束到天文曙光開始（整夜，合歡山預設）；
              evening = 天文暮光結束到午夜 24:00（傍晚，學校預設）。
  - 月亮在地平線上的時間不算黑暗（不考慮月亮亮度與高度）。
--nights N（N ≥ 2）：每列是「從該日起連續住 N 晚」。
  - 至少一晚晴 = 歷史上同半月出發的連續 N 晚中，至少一晚「20、21 時皆晴」的比例（直接數，不假設各晚獨立；
    95% 區間為年區塊拔靴法）。分數 = 至少一晚晴 × N 晚平均無月比例。
  - 隔天放假 = N 個隔天早上都放假；黑暗足夠 = N 晚中最少的無月黑暗時數達標。
假日不乘權重：輸出「隔天放假」欄位；加 --only-days-off 只排隔天放假的晚上。
天文數值依查詢區間即時用 ephem 計算，不受天文表年份限制。
輸出：results/recommend/recommend_<site>_<start>_<end>.csv（UTF-8 BOM，Excel 可開）與 .md
"""
import sys
import argparse
import datetime as dt
import pathlib

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from hehuan import config as C          # noqa: E402
from hehuan import climatology as K     # noqa: E402
from hehuan.astro import night_ephem    # noqa: E402

SITES = {
    "hehuan": dict(name="合歡山觀星園（約 2,100 m）", stn="C0I480", table="c0i480_halfmonth_prob_evening_clear.csv",
                   alt_table="c0i480_halfmonth_prob_evening_clear_alt.csv", loc=(24.076, 121.171, 2106.0),
                   source="梅峰測站（2,165 m）露點差代理判斷 2015–2025，露點差 ≥ 2.21 °C（暫定，當地沒有雲量紀錄可以驗證）",
                   note="只看得到測站高度的低雲與霧，看不到高雲。寬鬆門檻是露點差 ≥ 1.14 °C。機率只用來比較日期的好壞，不是準確的晴夜機率。"
                        "用阿里山的人工雲量檢查，主要門檻在 7 到 10 月偏低、4 月偏高。",
                   window="night"),
    "summit": dict(name="合歡山測站（3,402 m，對照用）", stn="C0H9C0", table="c0h9c0_halfmonth_prob_evening_clear.csv",
                   source="合歡山測站露點差代理判斷 2011–2025（方法在玉山驗證，未在合歡山實地驗證，暫定）",
                   note="這是 3,402 m 的結果，不能直接用在約 2,100 m 的觀星園，夏季差最多。", window="night"),
    "taipei": dict(name="學校（臺北）", stn="466920", table="466920_halfmonth_prob_evening_clear.csv",
                   source="臺北測站人工雲量觀測 2008–2017（直接觀測）", window="evening"),
}
WEEKDAY = "一二三四五六日"


def half_key(d: pd.Timestamp) -> str:
    return f"{d.month:02d}{'a' if d.day <= 15 else 'b'}"


def load_calendar():
    cal = pd.read_csv(C.PROCESSED / "calendar" / "tw_calendar.csv", parse_dates=["date"]).set_index("date")
    cal["is_holiday"] = cal["is_holiday"].astype(str).str.lower().eq("true")
    return cal


def day_off(cal, d: pd.Timestamp):
    """(is the day off?, source). Outside the official calendar fall back to Saturday/Sunday."""
    if d in cal.index and cal.loc[d, "source"] == "dgpa":
        return bool(cal.loc[d, "is_holiday"]), "人事總處"
    return d.weekday() >= 5, "僅週末"


def remark(cal, d):
    if d in cal.index and isinstance(cal.loc[d, "remark"], str):
        return cal.loc[d, "remark"]
    return ""


def load_labels(stn):
    """Nightly evening_clear labels (1/0/NaN), 2026 onwards excluded."""
    lab = pd.read_csv(C.PROCESSED / "labels" / f"{stn}_night_labels.csv", index_col="night", parse_dates=["night"])
    for c in [c for c in ("evening_clear", "evening_clear_alt") if c in lab]:
        lab[c] = lab[c].map({True: 1.0, False: 0.0, "True": 1.0, "False": 0.0}).astype(float)
    return lab[lab.index < "2026-01-01"]


def recommend(start, end, site="hehuan", window=None, min_dark=2.0, only_days_off=False, nights=1):
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    if nights < 1 or nights > 7:
        raise ValueError("--nights 請給 1 到 7")
    if e < s:
        raise ValueError(f"結束日期 {end} 早於開始日期 {start}")
    if (e - s).days > 731:
        raise ValueError("查詢區間請不要超過兩年")
    cfg = SITES[site]
    window = window or cfg["window"]
    prob = pd.read_csv(C.RESULTS / "tables" / cfg["table"], index_col=0)
    alt = pd.read_csv(C.RESULTS / "tables" / cfg["alt_table"], index_col=0) if "alt_table" in cfg else None
    st = C.station(cfg["stn"])
    lat, lon, elev = cfg.get("loc", (st.lat, st.lon, st.alt_m))
    cal = load_calendar()
    rows = []
    for d in pd.date_range(s, e + pd.Timedelta(days=nights - 1), freq="D"):
        a = night_ephem(d.date(), lat, lon, elev)
        p = prob.loc[half_key(d)]
        off_next, cal_src = day_off(cal, d + pd.Timedelta(days=1))
        if window == "night":
            dark_h, win_h = a["dark_hours"], a["night_hours"]
        else:
            dark_h, win_h = a["dark_hours_evening"], a["evening_hours"]
        frac = dark_h / win_h if win_h else 0.0
        rows.append({
            "日期": d.date().isoformat(), "星期": WEEKDAY[d.weekday()], "隔天放假": "是" if off_next else "否",
            "晴天機率": round(float(p["p"]), 3), "機率95%區間": f"{p['ci_lo']:.2f}–{p['ci_hi']:.2f}",
            **({"寬鬆門檻機率": round(float(alt.loc[half_key(d), "p"]), 3)} if alt is not None else {}),
            "天文暮光結束": a["astro_dusk"].strftime("%H:%M"),
            "月出": a["moonrise"].strftime("%H:%M") if pd.notna(a["moonrise"]) else "-",
            "月沒": a["moonset"].strftime("%H:%M") if pd.notna(a["moonset"]) else "-",
            "月亮照亮%": round(100 * a["moon_illum"]),
            "時段長度h": round(win_h, 2), "無月黑暗h": round(dark_h, 2), "無月比例": round(frac, 2),
            "分數": round(float(p["p"]) * frac, 3),
            "隔天是": remark(cal, d + pd.Timedelta(days=1)), "日曆來源": cal_src,
        })
    df = pd.DataFrame(rows)
    if nights > 1:
        lab = load_labels(cfg["stn"])
        anya = K.consecutive_any(lab, "evening_clear_alt", nights) if alt is not None else None
        df = stays(df, K.consecutive_any(lab, "evening_clear", nights), nights, anya)
    if only_days_off:
        df = df[df["隔天放假"] == "是"]
    df["黑暗足夠"] = df["最少無月黑暗h" if nights > 1 else "無月黑暗h"] >= min_dark
    df = df.sort_values(["黑暗足夠", "分數", "無月黑暗h", "日期"], ascending=[False, False, False, True]).reset_index(drop=True)
    df.insert(0, "排名", range(1, len(df) + 1))
    if alt is not None:                                    # same ranking with the looser threshold
        k = df.assign(_s=(df["寬鬆門檻機率"] * df["無月比例"]).round(3)).sort_values(
            ["黑暗足夠", "_s", "無月黑暗h", "日期"], ascending=[False, False, False, True]).index
        df["寬鬆排名"] = pd.Series(range(1, len(df) + 1), index=k)
    return df, {**cfg, "site": site, "window": window, "min_dark": min_dark, "only_days_off": only_days_off,
                "nights": nights}


def stays(night_df, anyp, n, anya=None):
    """Turn per-night rows into one row per stay of n consecutive nights (keyed by the first night)."""
    out = []
    for i in range(len(night_df) - n + 1):
        w = night_df.iloc[i:i + n]
        first = w.iloc[0]
        a = anyp.loc[half_key(pd.Timestamp(first["日期"]))]
        frac = float(w["無月比例"].mean())
        out.append({
            "日期": first["日期"], "最後一晚": w.iloc[-1]["日期"], "星期": first["星期"],
            "隔天放假": "是" if (w["隔天放假"] == "是").all() else "否",
            "單晚晴機率": first["晴天機率"], "至少一晚晴": round(float(a["p_any"]), 3),
            "至少一晚晴95%區間": f"{a['ci_lo']:.2f}–{a['ci_hi']:.2f}", "每晚都晴": round(float(a["p_all"]), 3),
            "歷史樣本數": int(a["n"]),
            **({"寬鬆門檻機率": round(float(anya.loc[half_key(pd.Timestamp(first["日期"])), "p_any"]), 3)} if anya is not None else {}),
            "月亮照亮%": "→".join(str(v) for v in w["月亮照亮%"]),
            "最少無月黑暗h": float(w["無月黑暗h"].min()), "無月黑暗h": round(float(w["無月黑暗h"].mean()), 2),
            "無月比例": round(frac, 2), "分數": round(float(a["p_any"]) * frac, 3),
            "日曆來源": first["日曆來源"] if w["日曆來源"].nunique() == 1 else "混合",
        })
    return pd.DataFrame(out)


def to_markdown(df, meta, start, end, top):
    win = "整夜（天文暮光結束到曙光開始）" if meta["window"] == "night" else "傍晚（天文暮光結束到 24:00）"
    n = meta["nights"]
    extra = [f"- {meta['note']}"] if "note" in meta else []
    def show(cols):
        cols = [c for x in cols for c in ([x, "寬鬆排名"] if x == "排名" else [x, "寬鬆門檻機率"] if x in ("機率95%區間", "至少一晚晴95%區間") else [x])]
        return df.head(top)[[c for c in cols if c in df.columns]].to_markdown(index=False)
    if n > 1:
        cols = ["排名", "日期", "最後一晚", "星期", "隔天放假", "單晚晴機率", "至少一晚晴", "至少一晚晴95%區間", "每晚都晴",
                "月亮照亮%", "最少無月黑暗h", "無月比例", "分數"]
        return "\n".join([
            f"# 觀星日期推薦（連續 {n} 晚）：{meta['name']} {start} ～ {end}\n",
            f"- 每列是從「日期」起連住 {n} 晚。分數 = 至少一晚晴 × {n} 晚平均無月比例。活動時段：{win}。",
            f"- 至少一晚晴 = 歷史上同半月出發的連續 {n} 晚中，至少一晚「傍晚 20、21 時雲量皆 ≤ 2 成」的比例"
            f"（直接數，不假設各晚獨立）；資料：{meta['source']}。",
            f"- 隔天放假 = {n} 個隔天早上都放假。月亮照亮% 依各晚順序列出。",
            f"- {n} 晚中任一晚無月黑暗少於 {meta['min_dark']} 小時的排在最後。"
            + ("只列隔天都放假的。" if meta["only_days_off"] else ""),
            *extra, "", show(cols)])
    cols = ["排名", "日期", "星期", "隔天放假", "晴天機率", "機率95%區間", "月出", "月沒", "月亮照亮%", "無月黑暗h", "分數", "隔天是"]
    lines = [f"# 觀星日期推薦：{meta['name']} {start} ～ {end}\n",
             f"- 分數 = 晴天機率 × 活動時段中無月黑暗的比例。活動時段：{win}。",
             f"- 晴天機率 = 該半月「傍晚 20、21 時雲量皆 ≤ 2 成」的歷史比例；資料：{meta['source']}。",
             "- 同一個月內各晚的晴天機率幾乎一樣，排名主要由月亮決定；機率差 0.1 以內通常分不出高下（看 95% 區間）。",
             f"- 無月黑暗少於 {meta['min_dark']} 小時的晚上排在最後。" + ("只列隔天放假的晚上。" if meta["only_days_off"] else ""),
             *extra, "", show(cols)]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="觀星日期推薦")
    ap.add_argument("--site", default="hehuan", choices=sorted(SITES))
    ap.add_argument("--start", required=True, help="YYYY-MM-DD")
    ap.add_argument("--end", required=True, help="YYYY-MM-DD")
    ap.add_argument("--window", choices=["night", "evening"], default=None, help="預設：hehuan 與 summit 是 night、taipei 是 evening")
    ap.add_argument("--min-dark", type=float, default=2.0, help="活動時段中至少要有幾小時無月黑暗")
    ap.add_argument("--only-days-off", action="store_true", help="只列隔天放假的晚上")
    ap.add_argument("--nights", type=int, default=1, help="連續住幾晚（預設 1；≥2 時改算「至少一晚晴」）")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    try:
        df, meta = recommend(a.start, a.end, a.site, a.window, a.min_dark, a.only_days_off, a.nights)
    except (ValueError, KeyError) as err:
        sys.exit(f"錯誤：{err}")
    out = C.RESULTS / "recommend"; out.mkdir(exist_ok=True)
    stem = f"recommend_{a.site}_{a.start}_{a.end}" + (f"_{a.nights}nights" if a.nights > 1 else "")
    stem += "_daysoff" if a.only_days_off else ""
    df.to_csv(out / f"{stem}.csv", index=False, encoding="utf-8-sig")
    md = to_markdown(df, meta, a.start, a.end, a.top)
    (out / f"{stem}.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
