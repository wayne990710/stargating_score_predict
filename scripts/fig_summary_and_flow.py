# -*- coding: utf-8 -*-
"""Two diagrams of the science fair report: the graphical abstract (gap, method, skill, limits) and the flow of the dew-point-depression rule.
Numbers are the ones in the report text (results/REPORT_night1.md); nothing is computed here."""
import pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
F = pathlib.Path(__file__).resolve().parents[1] / "results" / "figures"
HEAD, ITEM, EDGE = "#1f4e79", "#e8eef5", "#1f4e79"


def box(ax, x, y, w, h, t, head=False, fs=9, fc=None, col=None):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.16", fc=fc or (HEAD if head else ITEM), ec="none" if head else EDGE, lw=0.6))
    ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", color=col or ("white" if head else "#111111"), fontsize=fs, fontweight="bold" if head else "normal", linespacing=1.25)


def arrow(ax, a, b, t=None, fs=8):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=12, lw=1.4, color="#222222", shrinkA=0, shrinkB=0))
    if t: ax.text((a[0] + b[0]) / 2 + (0.12 if a[0] == b[0] else 0), (a[1] + b[1]) / 2 + (0 if a[0] == b[0] else 0.2), t, ha="left" if a[0] == b[0] else "center", va="center", fontsize=fs)


def summary():
    cols = [("缺口", ["玉山夜間人工雲量\n2022 年起沒有紀錄", "合歡山是自動站\n沒有雲量紀錄"]),
            ("方法", ["① 露點差 ≥ 2.2°C\n且前 3 小時無雨", "② Himawari 衛星\n判斷上方的雲"]),
            ("能力", ["玉山 kappa 0.60\n（ERA5 是 0.49）", "加上衛星 0.64\n合歡山 11 到 2 月較晴"]),
            ("極限", ["看不到測站\n上方的雲", "門檻不能直接跨站\n鹿林的表現較差"])]
    W, GAP, HH, IH, IG = 2.5, 0.55, 0.62, 0.92, 0.16
    fig, ax = plt.subplots(figsize=(7.4, 2.6), dpi=220)
    for i, (name, items) in enumerate(cols):
        x = i * (W + GAP); box(ax, x, 0, W, HH, name, head=True, fs=12)
        if i < 3: arrow(ax, (x + W + 0.07, HH / 2), (x + W + GAP - 0.07, HH / 2))
        for k, t in enumerate(items): box(ax, x + 0.05, -(0.22 + k * (IH + IG)) - IH, W - 0.1, IH, t, fs=9.5)
    ax.set_xlim(-0.05, 4 * W + 3 * GAP + 0.05); ax.set_ylim(-(0.22 + 2 * (IH + IG)) + 0.1, HH + 0.05); ax.set_aspect("equal"); ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1); fig.savefig(F / "fig_graphical_abstract.png", bbox_inches="tight", pad_inches=0.03); plt.close(fig)


def flow():
    fig, ax = plt.subplots(figsize=(7.4, 1.7), dpi=220)
    H = 0.72; y = 1.25; xs = [0, 2.55, 5.1, 7.65, 10.2]; w = [2.1, 2.1, 2.1, 2.1, 1.5]
    top = ["自動站的氣溫\n與相對濕度", "露點差\n（Magnus 公式）", "露點差\n≥ 2.2°C？", "前 3 小時\n無雨？", "判為晴"]
    for i, t in enumerate(top):
        box(ax, xs[i], y, w[i], H, t, head=i == 4, fs=9, fc="#1b6e3c" if i == 4 else ("#fff4d6" if i in (2, 3) else None))
        if i < 4: arrow(ax, (xs[i] + w[i] + 0.04, y + H / 2), (xs[i + 1] - 0.04, y + H / 2), "是" if i >= 2 else None)
    box(ax, xs[2], 0, xs[3] + w[3] - xs[2], H, "判為不晴", head=True, fs=9, fc="#b3261e")
    for i in (2, 3): arrow(ax, (xs[i] + w[i] / 2, y - 0.03), (xs[i] + w[i] / 2, H + 0.03), "否")
    box(ax, xs[0], 0, xs[1] + w[1] - xs[0], H, "真值：人工雲量 ≤ 2 成為晴\n和規則的判定比較，算 kappa", fs=9)
    ax.set_xlim(-0.05, xs[4] + w[4] + 0.05); ax.set_ylim(-0.05, y + H + 0.05); ax.set_aspect("equal"); ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1); fig.savefig(F / "fig_rule_flow.png", bbox_inches="tight", pad_inches=0.03); plt.close(fig)


if __name__ == "__main__":
    summary(); flow()
