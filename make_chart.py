"""Chart: share of alerts that are correct, as the fault becomes more common.

Early check: flag at 2 or more heater blocks a week, scored on all 270 homes.
Final checks: held-out flags from the committed score files.
"""
import os
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RESULTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")

def rates(df, fault, flag):
    return flag[df[fault]].mean(), flag[~df[fault]].mean()

heater = pd.read_csv(os.path.join(RESULTS, "final_test_scores_heater.csv"))
hot = pd.read_csv(os.path.join(RESULTS, "final_test_scores_hotwater.csv"))
checks = [
    ("Early heater check", "#f47230", rates(heater, "has_i", (heater["heater_1.0h"] >= 2.0).astype(float))),
    ("Final heater check", "#257de0", rates(heater, "has_i", heater.flag)),
    ("Final hot-water check", "#00b894", rates(hot, "has_l", hot.flag)),
]

p = np.linspace(0.001, 0.40, 400)
fig, ax = plt.subplots(figsize=(8, 4.8), dpi=160)
for name, color, (recall, fpr) in checks:
    correct = p * recall / (p * recall + (1 - p) * fpr)
    at5 = 0.05 * recall / (0.05 * recall + 0.95 * fpr)
    print(f"{name}: finds {recall:.1%}, flags {fpr:.1%} of healthy homes, {at5:.0%} correct at 5%")
    ax.plot(p * 100, correct * 100, color=color, lw=2,
            label=f"{name} (finds {recall:.0%} of faults)")

ax.axvline(5, color="#9c9c9c", lw=1, ls=(0, (4, 3)), zorder=0)
ax.text(5.6, 3, "example: 5% of homes", color="#5f5f5f", fontsize=9)
ax.set(xlim=(0, 40), ylim=(0, 100),
       xlabel="Homes that really have the fault (%)", ylabel="Alerts that are correct (%)")
ax.set_title("The rarer the fault, the fewer alerts are right", loc="left", fontsize=13, weight="bold")
ax.grid(axis="y", color="#e6e6e6", lw=0.8)
ax.set_axisbelow(True)
for side in ("top", "right", "left"):
    ax.spines[side].set_visible(False)
ax.tick_params(length=0, colors="#5f5f5f")
ax.legend(framealpha=1, edgecolor="white", loc="lower right", bbox_to_anchor=(1, 0.08), fontsize=9.5)
fig.text(0.01, 0.01, "Simulated faults on 54 real heat pump systems. The true fault rate is not known.",
         fontsize=8.5, color="#5f5f5f")
fig.tight_layout(rect=(0, 0.035, 1, 1))
fig.savefig(os.path.join(RESULTS, "prevalence_chart.png"))
