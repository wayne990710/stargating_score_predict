# -*- coding: utf-8 -*-
"""Report figure (line chart with shaded year-block intervals): monthly share of evenings at Hehuanshan that both the rule and the satellite (BT tests) call clear, with year-block intervals.
Reads results/tables/prereview_B_hehuan_both_clear_monthly.csv (scripts/prereview_checks.py B)."""
import pathlib
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
plt.rcParams["font.family"] = ["Microsoft JhengHei", "DejaVu Sans"]
ROOT = pathlib.Path(__file__).resolve().parents[1]
d = pd.read_csv(ROOT / "results" / "tables" / "prereview_B_hehuan_both_clear_monthly.csv")
d.columns = ["period", "month"] + list(d.columns[2:]); d = d[d.month.astype(str).str.isdigit()].copy(); d["month"] = d.month.astype(int)
fig, ax = plt.subplots(figsize=(7.2, 2.9), dpi=220)
for per, lab, c, ls, mk in (("2015-07 到 2024", "2015 年 7 月到 2024 年", "#1f4e79", "-", "o"), ("2020 到 2024", "2020 到 2024 年", "#c0392b", "--", "s")):
    g = d[d.period == per].sort_values("month")
    ax.fill_between(g.month, g.both_lo, g.both_hi, color=c, alpha=.13, linewidth=0)
    ax.plot(g.month, g.both, color=c, ls=ls, marker=mk, ms=4, lw=1.5, label=lab)
ax.set_xticks(range(1, 13)); ax.set_xticklabels([f"{m} 月" for m in range(1, 13)]); ax.set_ylabel("地面與衛星都判晴的比例", fontsize=9); ax.set_ylim(0, .6); ax.set_xlim(.7, 12.3)
ax.grid(axis="y", color="#dddddd", lw=.6); ax.set_axisbelow(True)
ax.spines[["top", "right"]].set_visible(False); ax.legend(frameon=False, fontsize=8, loc="upper center", ncol=2)
fig.tight_layout(); fig.savefig(ROOT / "results" / "figures" / "fig_hehuan_both_clear_monthly.png"); plt.close(fig)
