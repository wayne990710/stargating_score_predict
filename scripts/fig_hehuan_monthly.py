# -*- coding: utf-8 -*-
"""Report figure: monthly share of evenings at Hehuanshan that both the rule and the satellite (BT tests) call clear, with year-block intervals.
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
for k, (per, lab, c) in enumerate((("2015-07 到 2024", "2015 年 7 月到 2024 年", "#3b6ea5"), ("2020 到 2024", "2020 到 2024 年", "#b9c7d8"))):
    g = d[d.period == per].sort_values("month"); x = g.month + (k - .5) * .38
    ax.bar(x, g.both, .36, color=c, label=lab)
    ax.errorbar(x, g.both, yerr=[g.both - g.both_lo, g.both_hi - g.both], fmt="none", ecolor="#333333", elinewidth=.8, capsize=2)
ax.set_xticks(range(1, 13)); ax.set_xticklabels([f"{m} 月" for m in range(1, 13)]); ax.set_ylabel("都判晴的夜晚比例"); ax.set_ylim(0, .5)
ax.spines[["top", "right"]].set_visible(False); ax.legend(frameon=False, fontsize=8, loc="upper center")
fig.tight_layout(); fig.savefig(ROOT / "results" / "figures" / "fig_hehuan_both_clear_monthly.png"); plt.close(fig)
