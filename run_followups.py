"""Follow-ups 2026-12-29: SPF bias factor stability, legionella grouped CV,
immersion false-positive characterisation. Uses analysis.py as supplied.
Flow temperature pulled from HeatpumpMonitor public API (heatpump_flowT,
30-min average), same 54 kept systems / season as real swap. CC BY 4.0.
"""
import sys, os, json, time, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
import numpy as np, pandas as pd
import background, faults, detect
from analysis import bias_factor_table, report_bias, grouped_threshold_cv

BASE_DIR = os.path.dirname(__file__)
DATA = os.path.join(BASE_DIR, "data")
FLOW_CACHE = os.path.join(DATA, "hpm_flowT_2025-11_2026-03.csv.gz")

df = pd.read_csv(os.path.join(DATA, "hpm_extract_2025-11_2026-03.csv.gz"), parse_dates=["timestamp"])
meta = pd.read_csv(os.path.join(DATA, "hpm_systems.csv")).set_index("id")

# kept set: identical filter to run_real.py
keep_ids = []
for sid, g in df.groupby("system_id"):
    both = g.elec_w.notna() & g.heat_w.notna()
    comp = both.mean()
    elec = (g.elec_w * 0.5 / 1000)[both].sum(); heat = (g.heat_w * 0.5 / 1000)[both].sum()
    spf = heat / elec if elec > 0 else np.nan
    if comp >= 0.90 and 1.8 <= spf <= 6.5 and elec > 500:
        keep_ids.append(sid)
print(f"kept systems: {len(keep_ids)}")

# ---- pull flow temperature if not cached ----
if os.path.exists(FLOW_CACHE):
    flow = pd.read_csv(FLOW_CACHE, parse_dates=["timestamp"])
    print("flow cache loaded", flow.shape)
else:
    frames = []
    idx = pd.date_range("2025-11-01", "2026-04-01", freq="30min", inclusive="left", tz="UTC")
    for sid in keep_ids:
        url = (f"https://heatpumpmonitor.org/timeseries/data?id={sid}&feeds=heatpump_flowT"
               f"&start=01-11-2025&end=01-04-2026&interval=1800&average=1")
        for a in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 heatpump-spike-research"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    data = json.load(r)
                break
            except Exception as e:
                print("retry", sid, e); time.sleep(3 * (a + 1))
        s = pd.Series({pd.Timestamp(ts, unit="ms", tz="UTC"): v for ts, v in data.get("heatpump_flowT", [])})
        f = pd.DataFrame({"timestamp": idx, "t_flow": s.reindex(idx).values, "system_id": sid})
        frames.append(f)
        print(sid, "flow non-null", int(f.t_flow.notna().sum()), "/", len(f))
        time.sleep(0.3)
    flow = pd.concat(frames, ignore_index=True)
    flow.to_csv(FLOW_CACHE, index=False, compression="gzip")
    print("saved", FLOW_CACHE, flow.shape)

# ---- 1. bias factor ----
tidy = df[df.system_id.isin(keep_ids)].merge(flow, on=["timestamp", "system_id"], how="left")
tidy = tidy[tidy.elec_w.notna() & tidy.heat_w.notna()].copy()
tidy["ts"] = tidy.timestamp.dt.tz_localize(None)
tidy["heat"] = tidy.heat_w * 0.5 / 1000
tidy["elec"] = tidy.elec_w * 0.5 / 1000

print("\n=== 1. SPF bias factor (analysis.py defaults, base_t=18) ===")
B = bias_factor_table(tidy[["system_id", "ts", "heat", "elec", "t_out", "t_flow"]])
report_bias(B)

# heat-weighted and running-only mean flow temp (all-slot mean is diluted by off periods)
extra = []
for sid, g in tidy.groupby("system_id"):
    gf = g[g.t_flow.notna() & (g.t_flow > 5) & (g.t_flow < 80)]
    run = gf[gf.elec_w > 200]
    extra.append(dict(system_id=sid,
                      flow_heatweighted=float(np.average(gf.t_flow, weights=gf.heat_w.clip(lower=0))) if len(gf) and gf.heat_w.clip(lower=0).sum() > 0 else np.nan,
                      flow_running=float(run.t_flow.mean()) if len(run) else np.nan,
                      flow_coverage=float(g.t_flow.notna().mean()),
                      declared_flow_temp=float(meta.loc[sid, "flow_temp"]) if pd.notna(meta.loc[sid, "flow_temp"]) else np.nan))
B = B.merge(pd.DataFrame(extra), on="system_id", how="left")
try:
    from scipy.stats import pearsonr
except Exception:
    pearsonr = None
for col in ["mean_t_flow", "flow_running", "flow_heatweighted", "declared_flow_temp", "mean_t_out", "true_spf"]:
    sub = B.dropna(subset=[col])
    r = np.corrcoef(sub[col], sub.bias)[0, 1]
    p = pearsonr(sub[col], sub.bias).pvalue if pearsonr else np.nan
    print(f"corr bias vs {col}: r={r:+.3f} p={p:.3g} n={len(sub)}  ({col} median {sub[col].median():.1f}, IQR {sub[col].quantile(.25):.1f}-{sub[col].quantile(.75):.1f}, range {sub[col].min():.1f}-{sub[col].max():.1f})")
print(f"flow coverage: median {B.flow_coverage.median():.1%} min {B.flow_coverage.min():.1%}")

for base_t in [15.5, 18.0]:
    Bb = bias_factor_table(tidy[["system_id", "ts", "heat", "elec", "t_out", "t_flow"]], base_t=base_t)
    corr = Bb.slope_ratio / Bb.bias.median(); err = (corr - Bb.true_spf).abs()
    print(f"base_t={base_t}: n={len(Bb)} bias med {Bb.bias.median():.3f} sd {Bb.bias.std():.3f} "
          f"corrected in-sample MAE {err.mean():.2f} within0.5 {(err<=.5).mean():.0%}")

# held-out correction, grouped by system, 6-fold x 10 seeds + leave-one-out
def heldout_correction(B, seeds=range(10), k=6):
    rows = []
    for seed in seeds:
        ids = B.system_id.unique().copy()
        np.random.default_rng(seed).shuffle(ids)
        for f in np.array_split(ids, k):
            tr = B[~B.system_id.isin(f)]; te = B[B.system_id.isin(f)]
            factor = tr.bias.median()
            err = (te.slope_ratio / factor - te.true_spf).abs()
            rows.append(dict(seed=seed, factor=factor, mae=err.mean(), within=(err <= .5).mean(), n=len(te)))
    R = pd.DataFrame(rows)
    # pooled per-system: average over seeds is not independent; report fold distribution
    print(f"held-out correction 6-fold x10 seeds: factor median {R.factor.median():.3f} "
          f"range {R.factor.min():.3f}-{R.factor.max():.3f}; fold MAE mean {R.mae.mean():.2f} sd {R.mae.std():.2f} "
          f"range {R.mae.min():.2f}-{R.mae.max():.2f}; fold within0.5 mean {R.within.mean():.0%} "
          f"range {R.within.min():.0%}-{R.within.max():.0%}")
    return R
Rho = heldout_correction(B)
loo_err = []
for _, row in B.iterrows():
    factor = B[B.system_id != row.system_id].bias.median()
    loo_err.append(abs(row.slope_ratio / factor - row.true_spf))
loo_err = np.array(loo_err)
print(f"leave-one-system-out correction: MAE {loo_err.mean():.2f} within0.5 {(loo_err<=.5).mean():.0%} max err {loo_err.max():.2f}")
# corrected band width: residual sd / prediction interval approx
resid = B.slope_ratio / B.bias.median() - B.true_spf
print(f"corrected residual: mean {resid.mean():+.2f} sd {resid.std():.2f} "
      f"10-90pct {resid.quantile(.1):+.2f} to {resid.quantile(.9):+.2f}")
B.to_csv(os.path.join(DATA, "bias_factor_table.csv"), index=False)

# ---- 2. legionella grouped CV ----
print("\n=== 2. Legionella grouped threshold CV (split by system) ===")
res = pd.read_csv(os.path.join(DATA, "real_swap_results.csv"))
rows = res.rename(columns={"sid": "system_id", "has_l": "has_fault", "spike": "stat"})[["system_id", "has_fault", "stat", "seed"]]
print(f"rows {len(rows)} systems {rows.system_id.nunique()} faulty rows {rows.has_fault.sum()} ({rows.has_fault.mean():.0%})")
all_folds = []
for seed in range(10):
    print(f"-- CV seed {seed} (pooled 5 injection replicates, grouped by system)")
    R = grouped_threshold_cv(rows, seed=seed)
    R["cv_seed"] = seed; all_folds.append(R)
F = pd.concat(all_folds, ignore_index=True)
print(f"\nPOOLED folds n={len(F)}: threshold median {F.thresh.median():.2f} range {F.thresh.min():.2f}-{F.thresh.max():.2f}")
print(f"held-out precision mean {F.precision.mean():.2f} sd {F.precision.std():.2f} range {F.precision.min():.2f}-{F.precision.max():.2f}")
print(f"held-out recall    mean {F.recall.mean():.2f} sd {F.recall.std():.2f} range {F.recall.min():.2f}-{F.recall.max():.2f}")
per_seed = F.groupby("cv_seed").agg(thr_med=("thresh", "median"), P=("precision", "mean"), R=("recall", "mean"))
print(per_seed.round(2).to_string())
print(f"per-seed P mean {per_seed.P.mean():.2f} sd {per_seed.P.std():.2f}; R mean {per_seed.R.mean():.2f} sd {per_seed.R.std():.2f}")
F.to_csv(os.path.join(DATA, "legionella_grouped_cv_folds.csv"), index=False)

print("\n-- sensitivity: single injection replicate (seed 7 only, 54 rows)")
rows7 = rows[rows.seed == 7]
f7 = []
for seed in range(10):
    R = grouped_threshold_cv(rows7, seed=seed); R["cv_seed"] = seed; f7.append(R)
F7 = pd.concat(f7, ignore_index=True)
print(f"seed7-only pooled folds n={len(F7)}: thr median {F7.thresh.median():.2f} range {F7.thresh.min():.2f}-{F7.thresh.max():.2f} "
      f"P mean {F7.precision.mean():.2f} sd {F7.precision.std():.2f} range {F7.precision.min():.2f}-{F7.precision.max():.2f} "
      f"R mean {F7.recall.mean():.2f} sd {F7.recall.std():.2f} range {F7.recall.min():.2f}-{F7.recall.max():.2f}")

# ---- 3. immersion FP characterisation (rerun replicates, capture blocks) ----
print("\n=== 3. Immersion false-positive blocks ===")
blocks_all = []
for seed in [7, 17, 27, 37, 47]:
    R = np.random.default_rng(seed)
    for i, sid in enumerate(keep_ids):
        g = df[df.system_id == sid].sort_values("timestamp").set_index("timestamp").copy()
        for c in ["elec_w", "heat_w", "t_out"]:
            g[c] = g[c].interpolate(limit=4, limit_direction="both")
        idx = g.index.tz_localize(None)
        hp_clean = (g.elec_w * 0.5 / 1000).values
        hp = pd.DataFrame({"elec": hp_clean.copy(), "heat": (g.heat_w * 0.5 / 1000).values,
                           "t_out": g.t_out.values, "day": (idx - idx[0]).days.values}, index=idx)
        r = np.random.default_rng(seed * 1000 + i)
        ev = R.random() < .35; solar = R.random() < .25
        has_i = R.random() < .40; has_l = R.random() < .30
        ti = np.zeros(len(hp), bool)
        if has_i: hp, ti = faults.stuck_immersion(hp, r)
        if has_l: hp, _ = faults.legionella_overfrequency(hp, r)
        bg = background.household(idx, seed=seed * 1000 + i, ev=ev, solar=solar)
        whole = pd.Series(hp.elec.values, index=idx) + bg
        det, blocks = detect.immersion_blocks(whole, idx, {"dhw_window": (16, 17)})
        # excess exactly as detector computes it
        base = whole.rolling(97, center=True, min_periods=12).quantile(.25).values
        excess = whole.values - base
        pos = {t: j for j, t in enumerate(idx)}
        weeks = (idx[-1] - idx[0]).days / 7
        flagged_home = len(blocks) / weeks >= 2.0
        for start, n in blocks:
            a = pos[start]; b = a + n
            seg = excess[a:b]
            blocks_all.append(dict(
                seed=seed, sid=sid, has_i=has_i, flagged_home=flagged_home,
                is_tp=bool(ti[a:b].any()), start_hour=idx[a].hour + idx[a].minute / 60,
                dow=idx[a].dayofweek, dur_h=n * 0.5, slots=n,
                mean_excess_kw=float(seg.mean() * 2), flat_cv=float(seg.std() / max(seg.mean(), 1e-6)),
                mean_whole_kw=float(whole.values[a:b].mean() * 2),
                mean_hp_clean_kw=float(hp_clean[a:b].mean() * 2),
                mean_bg_kw=float(bg.values[a:b].mean() * 2),
                mean_t_out=float(g.t_out.values[a:b].mean())))
BL = pd.DataFrame(blocks_all)
BL.to_csv(os.path.join(DATA, "immersion_blocks.csv"), index=False)
tp, fp = BL[BL.is_tp], BL[~BL.is_tp]
print(f"blocks total {len(BL)} TP {len(tp)} FP {len(fp)} block precision {len(tp)/len(BL):.2f}")
print(f"FP in healthy homes {len(fp[~fp.has_i])}, FP in faulty homes (non-overlapping) {len(fp[fp.has_i])}")
for name, d in [("TP", tp), ("FP", fp)]:
    print(f"{name}: hour median {d.start_hour.median():.1f} IQR {d.start_hour.quantile(.25):.1f}-{d.start_hour.quantile(.75):.1f}; "
          f"dur_h median {d.dur_h.median():.1f} dist {d.dur_h.value_counts(normalize=True).sort_index().round(2).to_dict()}; "
          f"mean_excess_kw median {d.mean_excess_kw.median():.2f} IQR {d.mean_excess_kw.quantile(.25):.2f}-{d.mean_excess_kw.quantile(.75):.2f}; "
          f"flat_cv median {d.flat_cv.median():.3f}; hp_clean_kw median {d.mean_hp_clean_kw.median():.2f}; bg_kw median {d.mean_bg_kw.median():.2f}")
bins = [0, 5, 7, 9, 12, 16, 17, 20.5, 23, 24]
for name, d in [("TP", tp), ("FP", fp)]:
    h = pd.cut(d.start_hour, bins).value_counts(normalize=True).sort_index()
    print(name, "hour bins", {str(k): round(float(v), 2) for k, v in h.items()})
print("FP dominant source (mean kW in block): bg>hp_clean share", float((fp.mean_bg_kw > fp.mean_hp_clean_kw).mean()))
print("FP by system top10:\n", fp.sid.value_counts().head(10).to_string())
print(f"FP systems: {fp.sid.nunique()} of {len(keep_ids)}; top3 share {fp.sid.value_counts().head(3).sum()/len(fp):.0%}, top5 {fp.sid.value_counts().head(5).sum()/len(fp):.0%}")
# home-level FP homes
home = BL.groupby(["seed", "sid"]).agg(blocks=("is_tp", "size"), has_i=("has_i", "first"), flagged=("flagged_home", "first")).reset_index()
# include homes with zero blocks from results file
res_home = res[["seed", "sid", "has_i", "flagged", "rate"]]
fp_homes = res_home[res_home.flagged & ~res_home.has_i]
print(f"home-level FP: {len(fp_homes)} of {len(res_home)} home-replicates; systems {sorted(fp_homes.sid.unique())} counts {fp_homes.sid.value_counts().to_dict()}")
print(f"home precision check: TP homes {int((res_home.flagged & res_home.has_i).sum())} FP homes {len(fp_homes)}")
# what if FP-cluster rules removed? cooking-window FP share, morning share etc (descriptive only)
for label, m in [("17:00-20:30", (fp.start_hour >= 17) & (fp.start_hour < 20.5)),
                 ("05:00-09:00", (fp.start_hour >= 5) & (fp.start_hour < 9)),
                 ("dur 1.0h", fp.dur_h == 1.0), ("dur>=2h", fp.dur_h >= 2.0),
                 ("excess<2.6kW", fp.mean_excess_kw < 2.6), ("excess>3.4kW", fp.mean_excess_kw > 3.4)]:
    print(f"FP {label}: {m.mean():.0%} of FP; TP same: "
          f"{ {'17:00-20:30': (tp.start_hour>=17)&(tp.start_hour<20.5), '05:00-09:00': (tp.start_hour>=5)&(tp.start_hour<9), 'dur 1.0h': tp.dur_h==1.0, 'dur>=2h': tp.dur_h>=2.0, 'excess<2.6kW': tp.mean_excess_kw<2.6, 'excess>3.4kW': tp.mean_excess_kw>3.4}[label].mean():.0%}")
print("\ndone")
