"""Two follow-ups to the real-data swap.

1. bias_factor_table: is the SPF underestimate a STABLE factor, or does it move with
   something an HDF cannot see? If stable, a corrected SPF band may be recoverable.
   If it tracks flow temperature, the correction is circular and SPF stays dead.

2. grouped_threshold_cv: honest threshold selection. Split BY SYSTEM, never by event,
   or the same home's hot-water rhythm appears in train and test and the number lies.

Input for (1): tidy frame with columns
    system_id, ts (datetime), heat (kWh/interval), elec (kWh/interval),
    t_out (C), and optionally t_flow (C).
Input for (2): one row per system: system_id, has_fault (bool), stat (float).
"""
import numpy as np, pandas as pd

def _daily(g):
    d = g.set_index("ts").resample("D").agg(
        {"heat": "sum", "elec": "sum", "t_out": "mean",
         **({"t_flow": "mean"} if "t_flow" in g else {})}).dropna()
    return d

def _slope(y, hdd):
    A = np.vstack([hdd, np.ones(len(hdd))]).T
    return float(np.linalg.lstsq(A, y, rcond=None)[0][0])

def bias_factor_table(df, base_t=18.0, min_days=60):
    rows = []
    for sid, g in df.groupby("system_id"):
        d = _daily(g)
        if len(d) < min_days:
            continue
        hdd = np.clip(base_t - d.t_out.values, 0, None)
        if (hdd > 0.5).sum() < min_days * 0.6:
            continue
        se, sh = _slope(d.elec.values, hdd), _slope(d.heat.values, hdd)
        if se <= 0 or sh <= 0:
            continue
        true_spf = d.heat.sum() / d.elec.sum()
        ratio = sh / se
        rows.append(dict(system_id=sid, true_spf=true_spf, slope_ratio=ratio,
                         bias=ratio / true_spf,
                         mean_t_flow=float(d.t_flow.mean()) if "t_flow" in d else np.nan,
                         mean_t_out=float(d.t_out.mean()), days=len(d)))
    return pd.DataFrame(rows)

def report_bias(B):
    print(f"n systems {len(B)}")
    print(f"bias factor: median {B.bias.median():.3f}  IQR {B.bias.quantile(.25):.3f}-{B.bias.quantile(.75):.3f}"
          f"  sd {B.bias.std():.3f}  range {B.bias.min():.3f}-{B.bias.max():.3f}")
    corrected = B.slope_ratio / B.bias.median()
    err = (corrected - B.true_spf).abs()
    print(f"if corrected by the median factor: MAE {err.mean():.2f}, within 0.5: {(err <= .5).mean():.0%}")
    if B.mean_t_flow.notna().any():
        sub = B.dropna(subset=["mean_t_flow"])
        r = np.corrcoef(sub.mean_t_flow, sub.bias)[0, 1]
        print(f"correlation of bias with mean flow temperature: r = {r:+.2f}  (n={len(sub)})")
        print("  |r| high  -> correction needs flow temp, which an HDF lacks. SPF stays dead.")
        print("  |r| low   -> a fixed correction may hold. Then test it on a held-out split.")
    r2 = np.corrcoef(B.mean_t_out, B.bias)[0, 1]
    print(f"correlation of bias with mean outdoor temperature: r = {r2:+.2f}")

def grouped_threshold_cv(rows, lower_is_fault=True, k=6, grid=None, seed=0):
    """rows: DataFrame[system_id, has_fault, stat]. Threshold chosen on train folds only."""
    rows = rows.dropna(subset=["stat"]).reset_index(drop=True)
    g = rows.system_id.unique()
    rng = np.random.default_rng(seed); rng.shuffle(g)
    folds = np.array_split(g, k)
    if grid is None:
        grid = np.quantile(rows.stat, np.linspace(.05, .95, 60))
    out = []
    for f in folds:
        te = rows[rows.system_id.isin(f)]; tr = rows[~rows.system_id.isin(f)]
        if tr.has_fault.sum() == 0 or len(te) == 0:
            continue
        best = (-1, None)
        for t in grid:
            flag = tr.stat < t if lower_is_fault else tr.stat > t
            tp = (flag & tr.has_fault).sum()
            pr = tp / max(flag.sum(), 1); rc = tp / max(tr.has_fault.sum(), 1)
            f1 = 2 * pr * rc / max(pr + rc, 1e-9)
            if f1 > best[0]:
                best = (f1, t)
        t = best[1]
        flag = te.stat < t if lower_is_fault else te.stat > t
        tp = (flag & te.has_fault).sum()
        out.append(dict(thresh=t, n_test=len(te),
                        precision=tp / max(flag.sum(), 1),
                        recall=tp / max(te.has_fault.sum(), 1)))
    R = pd.DataFrame(out)
    print(f"{len(R)} folds, grouped by system")
    print(f"  threshold chosen on train: median {R.thresh.median():.2f} (spread {R.thresh.min():.2f}-{R.thresh.max():.2f})")
    print(f"  HELD-OUT precision {R.precision.mean():.2f} +/- {R.precision.std():.2f}")
    print(f"  HELD-OUT recall    {R.recall.mean():.2f} +/- {R.recall.std():.2f}")
    return R
