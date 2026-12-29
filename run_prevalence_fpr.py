"""Prevalence correction, FPR<=2% grouped threshold selection, FP-system inspection.

n=54 systems is the independent count. 270 rows = 54 systems x 5 injection/
background replicates; replicates reuse the same real trace, so pooled counts
overstate certainty. Thresholds chosen on training systems only (grouped
6-fold, 10 CV seeds), target healthy-home FPR <=2%, evaluated held-out.
No tuning beyond this step. ISSDA/CER not touched.
"""
import os
import numpy as np, pandas as pd

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
D = pd.read_csv(os.path.join(DATA, "real_swap_results.csv"))
meta = pd.read_csv(os.path.join(DATA, "hpm_systems.csv")).set_index("id")
BL = pd.read_csv(os.path.join(DATA, "immersion_blocks.csv"))

def prf(flag, truth):
    flag = np.asarray(flag, bool); truth = np.asarray(truth, bool)
    tp = int((flag & truth).sum()); fp = int((flag & ~truth).sum())
    fn = int((~flag & truth).sum()); tn = int((~flag & ~truth).sum())
    return dict(tp=tp, fp=fp, fn=fn, tn=tn,
                precision=tp / max(tp + fp, 1), recall=tp / max(tp + fn, 1),
                fpr=fp / max(fp + tn, 1), prevalence=float(truth.mean()))

def adj_precision(recall, fpr, prev):
    return recall * prev / (recall * prev + fpr * (1 - prev))

print(f"systems {D.sid.nunique()} rows {len(D)} (5 replicates, not independent)")

# ---------- 1. prevalence correction ----------
rows = []
# immersion at fixed >=2.0/wk; legionella at grouped-CV operating point
# (held-out P0.80 R0.86 at 28.9% prevalence -> implied FPR) and pooled thr 1.87 check
imm = prf(D.flagged, D.has_i)
leg_cv_p, leg_cv_r, leg_prev = 0.80, 0.86, float(D.has_l.mean())
leg_cv_fpr = leg_cv_r * leg_prev * (1 - leg_cv_p) / (leg_cv_p * (1 - leg_prev))
leg_pool = prf(D.spike < 1.87, D.has_l)
leg_fixed = prf(D.leg_flagged, D.has_l)
for name, r, fpr in [("immersion >=2.0/wk fixed", imm["recall"], imm["fpr"]),
                     ("legionella grouped-CV op. point", leg_cv_r, leg_cv_fpr),
                     ("legionella pooled spike<1.87 (check)", leg_pool["recall"], leg_pool["fpr"]),
                     ("legionella fixed spike<1.50", leg_fixed["recall"], leg_fixed["fpr"])]:
    for prev in [0.40, 0.10, 0.05, 0.02]:
        rows.append(dict(check=name, recall=r, fpr=fpr, prevalence=prev,
                         adj_precision=adj_precision(r, fpr, prev)))
    print(f"{name}: recall {r:.3f} FPR {fpr:.3f} adjP " +
          " ".join(f"{p:.0%}->{adj_precision(r, fpr, p):.1%}" for p in [0.4, 0.1, 0.05, 0.02]))
print("immersion counts", imm); print("legionella pooled1.87", leg_pool, "fixed1.50", leg_fixed)
prev_df = pd.DataFrame(rows)
prev_df.to_csv(os.path.join(DATA, "prevalence_adjusted_precision.csv"), index=False)

# ---------- 2. grouped threshold selection, train FPR<=2% ----------
def grouped_fpr_cv(stat, truth, systems, higher_is_fault, seeds=range(10), k=6, target=0.02):
    df = pd.DataFrame(dict(sid=systems, stat=stat, truth=truth)).dropna()
    out = []
    for seed in seeds:
        ids = df.sid.unique().copy(); np.random.default_rng(seed).shuffle(ids)
        for fold, te_ids in enumerate(np.array_split(ids, k)):
            tr = df[~df.sid.isin(te_ids)]; te = df[df.sid.isin(te_ids)]
            # candidate thresholds: unique train stats; pick most sensitive
            # (lowest for higher-is-fault, highest otherwise) with train FPR<=target
            cands = np.sort(tr.stat.unique())
            if not higher_is_fault:
                cands = cands[::-1]
            chosen = None
            for t in cands:
                flag = tr.stat >= t if higher_is_fault else tr.stat < t
                if prf(flag, tr.truth)["fpr"] <= target:
                    chosen = t; break
            if chosen is None:  # even strictest candidate fails: flag nothing
                chosen = np.inf if higher_is_fault else -np.inf
            tr_m = prf(tr.stat >= chosen if higher_is_fault else tr.stat < chosen, tr.truth)
            te_m = prf(te.stat >= chosen if higher_is_fault else te.stat < chosen, te.truth)
            out.append(dict(cv_seed=seed, fold=fold, thresh=chosen, n_test=len(te),
                            n_test_systems=te.sid.nunique(), **{f"train_{x}": tr_m[x] for x in ["precision", "recall", "fpr"]},
                            **{f"test_{x}": te_m[x] for x in ["tp", "fp", "fn", "tn", "precision", "recall", "fpr"]}))
    return pd.DataFrame(out)

for name, stat, truth, higher in [("immersion rate/wk", D.rate, D.has_i, True),
                                  ("legionella spikiness", D.spike, D.has_l, False)]:
    F = grouped_fpr_cv(stat, truth, D.sid, higher)
    fn = "immersion_fpr2_cv_folds.csv" if higher else "legionella_fpr2_cv_folds.csv"
    F.to_csv(os.path.join(DATA, fn), index=False)
    per_seed = F.groupby("cv_seed").agg(thr_med=("thresh", "median"), P=("test_precision", "mean"),
                                        R=("test_recall", "mean"), FPR=("test_fpr", "mean"))
    # pooled held-out counts across folds within each seed (each system tested once per seed)
    pooled = F.groupby("cv_seed")[["test_tp", "test_fp", "test_fn", "test_tn"]].sum()
    pooled["P"] = pooled.test_tp / (pooled.test_tp + pooled.test_fp)
    pooled["R"] = pooled.test_tp / (pooled.test_tp + pooled.test_fn)
    pooled["FPR"] = pooled.test_fp / (pooled.test_fp + pooled.test_tn)
    print(f"\n{name}: train-FPR<=2% grouped 6-fold x10 seeds, {len(F)} folds")
    print(f" threshold median {F.thresh.median():.2f} IQR {F.thresh.quantile(.25):.2f}-{F.thresh.quantile(.75):.2f} "
          f"range {F.thresh.min():.2f}-{F.thresh.max():.2f}")
    print(f" fold held-out P mean {F.test_precision.mean():.2f} sd {F.test_precision.std():.2f} range {F.test_precision.min():.2f}-{F.test_precision.max():.2f}; "
          f"R mean {F.test_recall.mean():.2f} sd {F.test_recall.std():.2f} range {F.test_recall.min():.2f}-{F.test_recall.max():.2f}; "
          f"FPR mean {F.test_fpr.mean():.3f} sd {F.test_fpr.std():.3f} range {F.test_fpr.min():.3f}-{F.test_fpr.max():.3f}")
    print(f" per-seed pooled held-out (270 rows/seed): P mean {pooled.P.mean():.2f} range {pooled.P.min():.2f}-{pooled.P.max():.2f}; "
          f"R mean {pooled.R.mean():.2f} range {pooled.R.min():.2f}-{pooled.R.max():.2f}; "
          f"FPR mean {pooled.FPR.mean():.3f} range {pooled.FPR.min():.3f}-{pooled.FPR.max():.3f}")
    print(f" folds meeting FPR<=2%: {(F.test_fpr <= 0.02).mean():.0%}; seeds pooled FPR<=2%: {(pooled.FPR <= 0.02).sum()}/10")
    print(per_seed.round(3).to_string())

# ---------- 3. six FP systems ----------
print("\n=== six home-FP systems ===")
extract = pd.read_csv(os.path.join(DATA, "hpm_extract_2025-11_2026-03.csv.gz"), parse_dates=["timestamp"])
flow = pd.read_csv(os.path.join(DATA, "hpm_flowT_2025-11_2026-03.csv.gz"), parse_dates=["timestamp"])
extract = extract.merge(flow, on=["timestamp", "system_id"], how="left")
insp = []
for sid in [555, 451, 153, 752, 243, 662]:
    m = meta.loc[sid]
    d = D[D.sid == sid]; healthy = d[~d.has_i]
    bl = BL[(BL.sid == sid) & (~BL.has_i)]
    g = extract[extract.system_id == sid].copy()
    hi = g[g.elec_w >= 2000]
    cop_hi = (hi.heat_w / hi.elec_w)
    # sustained >=1h episodes at >=2kW in raw clean HP trace
    mask = (g.elec_w >= 2000).values; eps = []; i = 0
    while i < len(mask):
        if mask[i]:
            j = i
            while j < len(mask) and mask[j]:
                j += 1
            if j - i >= 2:
                eps.append(dict(slots=j - i, start=g.timestamp.iloc[i],
                                elec_kw=g.elec_w.iloc[i:j].mean() / 1000,
                                heat_kw=g.heat_w.iloc[i:j].mean() / 1000,
                                cop=g.heat_w.iloc[i:j].sum() / g.elec_w.iloc[i:j].sum()))
            i = j
        else:
            i += 1
    e = pd.DataFrame(eps)
    row = dict(sid=sid, location=m.location, manufacturer=m.hp_manufacturer, model=m.hp_model,
               hp_output_kw=m.hp_output, floor_area=m.floor_area, heat_loss=m.heat_loss,
               boundary=m.metering_boundary_code, inc_boost=m.metering_inc_boost,
               inc_immersion=m.metering_inc_immersion, uses_backup=m.uses_backup_heater,
               legionella_freq=m.legionella_frequency, legionella_immersion=m.legionella_immersion,
               declared_flow_temp=m.flow_temp, spf_true=float(d.spf_true.iloc[0]),
               healthy_reps=len(healthy), fp_reps=int(healthy.flagged.sum()),
               healthy_rate_mean=float(healthy.rate.mean()), healthy_rate_range=f"{healthy.rate.min():.2f}-{healthy.rate.max():.2f}",
               healthy_blocks=len(bl), blocks_per_healthy_rep=len(bl) / max(len(healthy), 1),
               block_hour_median=float(bl.start_hour.median()), block_dur_median_h=float(bl.dur_h.median()),
               block_excess_kw_median=float(bl.mean_excess_kw.median()),
               block_hp_kw_median=float(bl.mean_hp_clean_kw.median()),
               block_bg_kw_median=float(bl.mean_bg_kw.median()),
               block_bg_dominant_share=float((bl.mean_bg_kw > bl.mean_hp_clean_kw).mean()),
               raw_hi_slots=len(hi), raw_hi_elec_kw_median=float(hi.elec_w.median() / 1000),
               raw_hi_heat_kw_median=float(hi.heat_w.median() / 1000),
               raw_hi_cop_median=float(cop_hi.median()),
               raw_hi_flow_median=float(hi.t_flow.median()),
               episodes_ge1h=len(e), episodes_per_week=len(e) / 21.57,
               episode_cop_median=float(e.cop.median()) if len(e) else np.nan,
               episode_cop_lt1p3_share=float((e.cop < 1.3).mean()) if len(e) else np.nan)
    insp.append(row)
    print(row)
pd.DataFrame(insp).to_csv(os.path.join(DATA, "fp_systems_inspection.csv"), index=False)
print("\ndone")
