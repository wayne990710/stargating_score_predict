# -*- coding: utf-8 -*-
"""Two figures of the science fair report: the two-step scheme and the calibration of the clear-sky index."""
import pathlib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, Polygon
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
ROOT = pathlib.Path(__file__).resolve().parents[1]; F = ROOT / "results" / "figures"


def cloud(ax, x, y, w, c, a=1.0):
    for dx, dy, s in ((-.34, 0, .5), (-.1, .10, .62), (.18, .07, .55), (.38, -.01, .42)):
        ax.add_patch(Ellipse((x + dx * w, y + dy * w * .5), s * w, s * w * .34, fc=c, ec="none", alpha=a, zorder=3))


def scheme():
    fig, axs = plt.subplots(1, 3, figsize=(10, 3.7), dpi=220)
    cases = [("測站在雲霧裡", "第一步：露點差小\n判為不晴", "#b3261e"), ("測站上方有雲", "第一步：露點差大\n第二步：衛星看到上方有雲\n判為不晴", "#b3261e"),
             ("雲海在測站下方", "第一步：露點差大\n第二步：衛星看到上方沒有雲\n判為晴空", "#1b6e3c")]
    for i, (ax, (t, s, col)) in enumerate(zip(axs, cases)):
        ax.set_xlim(0, 10); ax.set_ylim(0, 10); ax.axis("off"); ax.add_patch(plt.Rectangle((0, 0), 10, 10, fc="#16233f", zorder=0))
        rng = np.random.default_rng(3); n = (30, 18, 60)[i]; lo = (7.9, 9.1, 5.9)[i]   # stars only above the cloud layer
        ax.scatter(rng.uniform(.3, 9.7, n), rng.uniform(lo, 9.8, n), s=rng.uniform(.5, 5, n), c="white", zorder=1)
        ax.add_patch(Polygon([(0, 0), (2.2, 2.2), (5, 5.2), (7.6, 2.4), (10, 0)], fc="#6b7a5a", zorder=2))
        if i == 0:
            for x, y in ((2.6, 5.0), (7.4, 5.0), (5, 4.6), (3.6, 6.2), (6.4, 6.2), (5, 5.6)): cloud(ax, x, y, 5.2, "#c9d1da", 1)
        elif i == 1:
            for x in (1.6, 5, 8.4): cloud(ax, x, 8.3, 5.0, "#c9d1da", 1)
        else:
            for x in (0.9, 9.1): cloud(ax, x, 1.9, 4.6, "#e3e8ee", 1)
        ax.plot([5], [5.4], marker="^", ms=9, c="#ffb300", mec="black", mew=.6, zorder=5)
        ax.text(5.5, 5.75, "測站", color="white" if i else "black", fontsize=11, zorder=6)
        ax.set_title(t, fontsize=14); ax.text(5, -.5, s, ha="center", va="top", fontsize=12, color=col)
    fig.subplots_adjust(left=.01, right=.99, top=.9, bottom=.25, wspace=.05); fig.savefig(F / "fig_two_step_scheme.png"); plt.close(fig)


def index():
    r = pd.read_csv(ROOT / "results/tables/week07_reliability.csv", encoding="utf-8-sig")
    fig, ax = plt.subplots(figsize=(5.2, 4.3), dpi=220)
    ax.plot([0, 100], [0, 100], c="gray", lw=1, ls="--", label="完全相符")
    for m, lab, c, k in (("M2 露點差+雨", "露點差與降雨", "#0b63a5", "o"), ("M3 露點差+雨+ERA5中高雲", "再加上 ERA5 中雲與高雲", "#d1671b", "s")):
        g = r[r.model == m]; ax.plot(g.index_mean, g.observed, marker=k, ms=5, c=c, label=lab)
    ax.set(xlim=(0, 100), ylim=(0, 100), xlabel="晴空指數（各組平均）", ylabel="人工觀測為晴的比例（%）"); ax.set_aspect("equal"); ax.grid(alpha=.25); ax.legend(frameon=False, loc="upper left")
    fig.tight_layout(); fig.savefig(F / "fig_clear_sky_index_calibration.png"); plt.close(fig)


if __name__ == "__main__":
    import sys
    scheme()
    if "--scheme" not in sys.argv:
        index()
