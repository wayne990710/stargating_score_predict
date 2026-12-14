# -*- coding: utf-8 -*-
"""Report figure: research framework (four stages, each with its data and methods). No data are read."""
import pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
ROOT = pathlib.Path(__file__).resolve().parents[1]
STAGES = [("單站判定", "玉山站", ["自動站的溫濕度", "露點差判定規則", "夜間人工雲量（真值）", "機器學習對照"]),
          ("多方驗證", "測站上方的雲", ["Himawari 衛星", "向下長波輻射", "紅外線雲感測器", "ERA5 再分析"]),
          ("跨站套用", "規則能否沿用", ["四個有人駐守的測站", "高山自動站", "事先訂定的標準"]),
          ("合歡山應用", "晴夜的月份統計", ["規則與衛星合用", "月份與時段的比例", "梅峰站（2,165 m）"])]
HEAD, ITEM, EDGE = "#1f4e79", "#e8eef5", "#1f4e79"
W, GAP, HH, IH, IG = 2.5, 0.55, 1.05, 0.62, 0.16
fig, ax = plt.subplots(figsize=(7.4, 3.3), dpi=220)
for i, (name, sub, items) in enumerate(STAGES):
    x = i * (W + GAP)
    ax.add_patch(FancyBboxPatch((x, 0), W, HH, boxstyle="round,pad=0,rounding_size=0.22", fc=HEAD, ec="none"))
    ax.text(x + W / 2, HH * 0.63, name, ha="center", va="center", color="white", fontsize=12.5, fontweight="bold")
    ax.text(x + W / 2, HH * 0.24, sub, ha="center", va="center", color="white", fontsize=8.5)
    if i < len(STAGES) - 1:
        ax.add_patch(FancyArrowPatch((x + W + 0.06, HH / 2), (x + W + GAP - 0.06, HH / 2), arrowstyle="-|>", mutation_scale=16, lw=2, color="#222222"))
    for k, t in enumerate(items):
        y = -(HH * 0.0 + 0.3 + k * (IH + IG)) - IH
        ax.add_patch(FancyBboxPatch((x + 0.1, y), W - 0.2, IH, boxstyle="round,pad=0,rounding_size=0.18", fc=ITEM, ec=EDGE, lw=0.6))
        ax.text(x + W / 2, y + IH / 2, t, ha="center", va="center", color="#111111", fontsize=9)
ax.set_xlim(-0.1, 4 * W + 3 * GAP + 0.1); ax.set_ylim(-(0.3 + 4 * (IH + IG)) - 0.05, HH + 0.1); ax.set_aspect("equal"); ax.axis("off")
fig.subplots_adjust(0, 0, 1, 1); fig.savefig(ROOT / "results" / "figures" / "fig_research_framework.png", bbox_inches="tight", pad_inches=0.03); plt.close(fig)
