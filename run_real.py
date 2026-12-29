"""Real-data swap: real HeatpumpMonitor HP traces + synthetic background (CER pending).
Faults injected with harness faults.py; detectors from harness detect.py see whole-home only.
Thresholds fixed from synthetic harness: immersion >=2.0 blocks/week, legionella spikiness <1.50.
Threshold sweeps reported separately, not used to pick headline numbers.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
import numpy as np, pandas as pd
import background, faults, detect

DATA = os.path.join(os.path.dirname(__file__), "data")
df = pd.read_csv(os.path.join(DATA, "hpm_extract_2025-11_2026-03.csv.gz"), parse_dates=["timestamp"])
meta = pd.read_csv(os.path.join(DATA, "hpm_systems.csv")).set_index("id")

homes = []
for sid, g in df.groupby("system_id"):
    g = g.sort_values("timestamp").set_index("timestamp")
    # completeness on elec+heat jointly
    both = g.elec_w.notna() & g.heat_w.notna()
    comp = both.mean()
    elec_kwh = g.elec_w * 0.5 / 1000
    heat_kwh = g.heat_w * 0.5 / 1000
    spf = heat_kwh[both].sum() / elec_kwh[both].sum() if elec_kwh[both].sum() > 0 else np.nan
    homes.append(dict(sid=sid, g=g, comp=comp, spf=spf,
                      elec_total=float(elec_kwh[both].sum()), heat_total=float(heat_kwh[both].sum())))
    print(f"system {sid} {meta.loc[sid,'location']} comp {comp:.1%} SPF {spf:.2f} "
          f"elec {elec_kwh[both].sum():.0f} kWh legionella {meta.loc[sid,'legionella_frequency']} "
          f"boundary H{meta.loc[sid,'metering_boundary_code']}")

keep = [h for h in homes if h["comp"] >= 0.90 and 1.8 <= h["spf"] <= 6.5 and h["elec_total"] > 500]
print(f"\nkept {len(keep)} of {len(homes)} (comp>=90%, SPF 1.8-6.5, elec>500kWh)")
print("dropped:", [(h["sid"], round(h["comp"], 2), round(h["spf"], 2)) for h in homes if h not in keep])

def run_replicate(seed):
    R = np.random.default_rng(seed)
    rows = []
    TP = FP = FN = 0
    for i, h in enumerate(keep):
        g = h["g"].copy()
        # interpolate short gaps only (<=4 slots = 2h); longer gaps stay NaN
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
        ti = np.zeros(len(hp), bool); tl = np.zeros(len(hp), bool)
        if has_i: hp, ti = faults.stuck_immersion(hp, r)
        if has_l: hp, tl = faults.legionella_overfrequency(hp, r)
        bg = background.household(idx, seed=seed * 1000 + i, ev=ev, solar=solar)
        whole = pd.Series(hp.elec.values, index=idx) + bg
        m = {"dhw_window": (16, 17)}
        det, blocks = detect.immersion_blocks(whole, idx, m)
        TP += int((det & ti).sum()); FP += int((det & ~ti).sum()); FN += int((~det & ti).sum())
        weeks = (idx[-1] - idx[0]).days / 7
        rate = len(blocks) / weeks
        spike = detect.dhw_spikiness(whole, idx, m)
        slope, inter, base = detect.degree_day_slope(whole, hp.t_out, idx)
        hl_kw = float(meta.loc[h["sid"], "heat_loss"])  # kW at design delta-T
        if hl_kw > 100:  # unit anomaly in source data (e.g. system 587: 5188 = W/K, not kW)
            hl_kw = hl_kw / 1000
        dt = meta.loc[h["sid"], "measured_design_DT"] if "measured_design_DT" in meta else np.nan
        dt = float(dt) if pd.notna(dt) and float(dt) > 5 else 24.0
        heat_per_hdd = hl_kw * 24 / dt  # kWh per HDD
        spf_est = heat_per_hdd / slope if slope and slope > 0 else np.nan
        # clean HP-only slope ratio (no background, no faults): structural bias check
        hp_clean_elec = pd.Series((h["g"].elec_w * 0.5 / 1000).values, index=idx)
        hp_clean_heat = pd.Series((h["g"].heat_w * 0.5 / 1000).values, index=idx)
        s_e, _, b_e = detect.degree_day_slope(hp_clean_elec, hp.t_out, idx)
        s_h, _, _ = detect.degree_day_slope(hp_clean_heat, hp.t_out, idx, base_t=b_e)
        rows.append(dict(sid=h["sid"], has_i=has_i, has_l=has_l, ev=ev, solar=solar,
                         rate=rate, flagged=rate >= 2.0, spike=spike,
                         leg_flagged=bool(spike < 1.50) if pd.notna(spike) else False,
                         leg_freq=meta.loc[h["sid"], "legionella_frequency"],
                         spf_true=h["spf"], spf_est=spf_est, base=base,
                         slope_ratio=(s_h / s_e if s_e and s_e > 0 else np.nan)))
    return pd.DataFrame(rows), (TP, FP, FN)

def pr(flag, truth):
    tp = int((flag & truth).sum()); fp = int((flag & ~truth).sum()); fn = int((~flag & truth).sum()); tn = int((~flag & ~truth).sum())
    return tp, fp, fn, tn, tp / max(tp + fp, 1), tp / max(tp + fn, 1)

all_rows = []
for seed in [7, 17, 27, 37, 47]:
    D, (TP, FP, FN) = run_replicate(seed)
    D["seed"] = seed; all_rows.append(D)
    tp, fp, fn, tn, p, r = pr(D.flagged, D.has_i)
    ltp, lfp, lfn, ltn, lp, lr = pr(D.leg_flagged, D.has_l)
    err = D.spf_est - D.spf_true
    print(f"\nseed {seed}: immersion home TP{tp} FP{fp} FN{fn} TN{tn} P{p:.2f} R{r:.2f} | "
          f"slot P{TP/max(TP+FP,1):.2f} R{TP/max(TP+FN,1):.2f}")
    print(f"  legionella TP{ltp} FP{lfp} FN{lfn} TN{ltn} P{lp:.2f} R{lr:.2f} | "
          f"spike faulty med {D[D.has_l].spike.median():.2f} healthy med {D[~D.has_l].spike.median():.2f}")
    print(f"  SPF MAE {err.abs().mean():.2f} median err {err.median():+.2f} within0.5 {(err.abs()<=.5).mean():.0%} "
          f"base med {D.base.median():.1f}C")

D = pd.concat(all_rows, ignore_index=True)
D.to_csv(os.path.join(DATA, "real_swap_results.csv"), index=False)
print("\n=== POOLED 5 replicates (home-replicates, same homes re-randomised) ===")
tp, fp, fn, tn, p, r = pr(D.flagged, D.has_i)
print(f"immersion home TP{tp} FP{fp} FN{fn} TN{tn} precision {p:.2f} recall {r:.2f}")
print(f"  block rate faulty: median {D[D.has_i].rate.median():.2f}/wk range {D[D.has_i].rate.min():.2f}-{D[D.has_i].rate.max():.2f}")
print(f"  block rate healthy: median {D[~D.has_i].rate.median():.2f}/wk range {D[~D.has_i].rate.min():.2f}-{D[~D.has_i].rate.max():.2f}")
ltp, lfp, lfn, ltn, lp, lr = pr(D.leg_flagged, D.has_l)
print(f"legionella (thr 1.50 fixed) TP{ltp} FP{lfp} FN{lfn} TN{ltn} precision {lp:.2f} recall {lr:.2f}")
for lf, sub in D.groupby("leg_freq"):
    a, b, c, dd, pp, rr = pr(sub.leg_flagged, sub.has_l)
    print(f"  legionella_freq={lf}: n{sub.shape[0]} P{pp:.2f} R{rr:.2f} spike healthy med {sub[~sub.has_l].spike.median():.2f} faulty med {sub[sub.has_l].spike.median():.2f}")
err = D.spf_est - D.spf_true
print(f"SPF slope (declared heat loss): MAE {err.abs().mean():.2f} median err {err.median():+.2f} within0.5 {(err.abs()<=.5).mean():.0%} true SPF med {D.spf_true.median():.2f} est med {D.spf_est.median():.2f}")
sr = D.drop_duplicates("sid")
serr = sr.slope_ratio - sr.spf_true
print(f"SPF clean HP-only slope ratio (per home, n={len(sr)}): MAE {serr.abs().mean():.2f} median err {serr.median():+.2f} within0.5 {(serr.abs()<=.5).mean():.0%} ratio med {sr.slope_ratio.median():.2f} true med {sr.spf_true.median():.2f}")

print("\n=== Threshold sweeps (separate, not headline) ===")
for thr in [1.0, 1.5, 2.0, 2.5, 3.0]:
    a, b, c, dd, pp, rr = pr(D.rate >= thr, D.has_i)
    print(f"immersion rate>={thr}/wk P{pp:.2f} R{rr:.2f}")
for thr in [1.2, 1.3, 1.4, 1.5, 1.6, 1.8, 2.0]:
    a, b, c, dd, pp, rr = pr(D.spike < thr, D.has_l)
    print(f"legionella spike<{thr} P{pp:.2f} R{rr:.2f}")
print("\nkill criteria pooled: discrete P>=0.8&R>=0.7 immersion", p >= .8 and r >= .7,
      "| legionella", lp >= .8 and lr >= .7, "| SPF >=70% within 0.5", (err.abs() <= .5).mean() >= .7)
