import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
import numpy as np, pandas as pd
import background, faults
from final_test import run_all

DATA = os.path.join(os.path.dirname(__file__), "data")
df = pd.read_csv(os.path.join(DATA, "hpm_extract_2025-11_2026-03.csv.gz"), parse_dates=["timestamp"])
meta = pd.read_csv(os.path.join(DATA, "hpm_systems.csv")).set_index("id")

systems = []
for sid, g in df.groupby("system_id"):
    g = g.sort_values("timestamp").set_index("timestamp")
    both = g.elec_w.notna() & g.heat_w.notna()
    comp = both.mean()
    elec_kwh = g.elec_w * 0.5 / 1000
    heat_kwh = g.heat_w * 0.5 / 1000
    spf = heat_kwh[both].sum() / elec_kwh[both].sum() if elec_kwh[both].sum() > 0 else np.nan
    systems.append(dict(sid=sid, g=g, comp=comp, spf=spf, elec_total=float(elec_kwh[both].sum())))

keep = [h for h in systems if h["comp"] >= 0.90 and 1.8 <= h["spf"] <= 6.5 and h["elec_total"] > 500]
print(f"kept {len(keep)} systems")

homes = []
for seed in [7, 17, 27, 37, 47]:
    R = np.random.default_rng(seed)
    for i, h in enumerate(keep):
        g = h["g"].copy()
        for c in ["elec_w", "heat_w", "t_out"]:
            g[c] = g[c].interpolate(limit=4, limit_direction="both")
        idx = g.index.tz_localize(None)
        hp = pd.DataFrame({"elec": (g.elec_w * 0.5 / 1000).values,
                           "heat": (g.heat_w * 0.5 / 1000).values,
                           "t_out": g.t_out.values,
                           "day": (idx - idx[0]).days.values}, index=idx)
        r = np.random.default_rng(seed * 1000 + i)
        ev = R.random() < .35; solar = R.random() < .25
        has_i = R.random() < .40; has_l = R.random() < .30
        if has_i: hp, ti = faults.stuck_immersion(hp, r)
        if has_l: hp, tl = faults.legionella_overfrequency(hp, r)
        bg = background.household(idx, seed=seed * 1000 + i, ev=ev, solar=solar)
        whole = pd.Series(hp.elec.values, index=idx) + bg
        homes.append(dict(system_id=h["sid"], load=whole,
                          meta={"dhw_window": (16, 17)},
                          has_i=bool(has_i), has_l=bool(has_l)))

print(f"homes {len(homes)}, has_i {sum(h['has_i'] for h in homes)}, has_l {sum(h['has_l'] for h in homes)}")
results = run_all(homes)
for res in results:
    name = "heater" if "heater" in res["check"].lower() or "Backup" in res["check"] else "hotwater"
    res["homes"].to_csv(os.path.join(DATA, f"final_test_scores_{name}.csv"), index=False)
