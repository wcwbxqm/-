# -*- coding: utf-8 -*-
"""Generate evaluation charts for the final defense deck."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import rcParams

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "results.json"
OUT = ROOT / "docs" / "assets" / "acceptance"
OUT.mkdir(parents=True, exist_ok=True)

rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans SC", "DejaVu Sans"]
rcParams["axes.unicode_minus"] = False

NAVY = "#0D1B2A"
BLUE = "#3B6EA5"
LIGHT = "#C9D6E5"
GOLD = "#C9A66B"
MUTED = "#64748B"


def clean(ax):
    for s in ["top", "right"]:
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#DCE0E6")
    ax.spines["bottom"].set_color("#DCE0E6")
    ax.tick_params(colors=MUTED, labelsize=10)
    ax.grid(axis="x", color="#E8ECF1", linewidth=0.8)
    ax.set_axisbelow(True)


r = json.loads(DATA.read_text(encoding="utf-8"))
t, re, sc = r["trace"], r["retrieval"], r["scheduling"]

# 1) trace: baselines vs. system
fig, ax = plt.subplots(figsize=(6.6, 3.5))
labels = ["最低掌握度", "只取本题知识点", "本系统（noisy-AND 溯源）"]
vals = [t["baseline_min_mastery_top1"] * 100, t["baseline_direct_top1"] * 100, t["top1"] * 100]
colors = [LIGHT, LIGHT, NAVY]
bars = ax.barh(labels, vals, color=colors, height=0.52)
for b, v in zip(bars, vals):
    ax.text(v + 1.2, b.get_y() + b.get_height() / 2, f"{v:.1f}%", va="center", color=NAVY, fontsize=11)
ax.set_xlim(0, 80)
ax.set_xlabel("根因 Top-1 准确率", color=MUTED, fontsize=10)
ax.set_title(f"根因溯源：Top-1 提升 {t['top1']*100 - t['baseline_direct_top1']*100:.1f} 个百分点", loc="left", color=NAVY, fontsize=12, pad=12)
ax.text(0.99, 0.92, f"Top-3 = {t['top3']*100:.1f}%  ·  80 例可控注入样本", transform=ax.transAxes, ha="right", color=MUTED, fontsize=9)
clean(ax)
fig.tight_layout()
fig.savefig(OUT / "eval_trace.png", dpi=220, facecolor="white")
plt.close(fig)

# 2) scheduling: reviews and gate violation
fig, axes = plt.subplots(1, 2, figsize=(8.2, 3.4))
pols = ["fixed", "fsrs", "gated", "dual"]
names = ["固定间隔", "纯 FSRS", "FSRS+掌握度", "双通道+门控"]
reviews = [sc["policies"][p]["reviews"] for p in pols]
viol = [sc["policies"][p]["gate_violation_rate"] * 100 for p in pols]
cols = [LIGHT, LIGHT, LIGHT, NAVY]
ax = axes[0]
b = ax.bar(names, reviews, color=cols, width=0.58)
for bar, v in zip(b, reviews):
    ax.text(bar.get_x() + bar.get_width() / 2, v + 2, f"{v:.1f}", ha="center", color=NAVY, fontsize=10)
ax.set_ylim(0, 190)
ax.set_title("90 天总复习次数", loc="left", color=NAVY, fontsize=11)
ax.tick_params(axis="x", rotation=15)
clean(ax)
ax = axes[1]
pols_g = ["fsrs", "gated", "dual"]
names_g = ["纯 FSRS", "FSRS+掌握度", "双通道+门控"]
viol = [sc["policies"][p]["gate_violation_rate"] * 100 for p in pols_g]
cols_g = [LIGHT, LIGHT, NAVY]
b = ax.bar(names_g, viol, color=cols_g, width=0.58)
for bar, v in zip(b, viol):
    ax.text(bar.get_x() + bar.get_width() / 2, v + 0.2, f"{v:.1f}%", ha="center", color=NAVY, fontsize=10)
ax.set_ylim(0, 9)
ax.set_title("先修违规率（越低越好）", loc="left", color=NAVY, fontsize=11)
ax.tick_params(axis="x", rotation=15)
clean(ax)
fig.tight_layout()
fig.savefig(OUT / "eval_schedule.png", dpi=220, facecolor="white")
plt.close(fig)

# 3) retrieval recall
fig, ax = plt.subplots(figsize=(5.6, 3.3))
labels = ["Recall@1", "Recall@3", "Recall@5"]
vals = [re["recall_at_1"] * 100, re["recall_at_3"] * 100, re["recall_at_5"] * 100]
b = ax.bar(labels, vals, color=[LIGHT, BLUE, NAVY], width=0.55)
for bar, v in zip(b, vals):
    ax.text(bar.get_x() + bar.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", color=NAVY, fontsize=11)
ax.set_ylim(0, 105)
ax.set_title(f"知识点检索（{re['queries']} 条题干）", loc="left", color=NAVY, fontsize=12, pad=12)
clean(ax)
fig.tight_layout()
fig.savefig(OUT / "eval_retrieval.png", dpi=220, facecolor="white")
plt.close(fig)

print("charts saved")
