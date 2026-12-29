"""Final go/no-go test for the two heat pump fault checks.

The rule is fixed before looking at results:
  choose the cutoff on training systems only, allowing at most 2% of healthy homes
  to be flagged, then score it on systems it has not seen.
  PASS = held-out false alarm rate <= 2% AND held-out recall >= 60%.

Input: a list of dicts, one per test home (put this file next to detect.py):
  system_id   the real heat pump system (homes sharing a system stay in the same fold)
  load        pd.Series, whole-home kWh per 30 min, DatetimeIndex
  meta        dict passed to detect.py, e.g. {"dhw_window": (16, 17)}
  has_i       bool, stuck heater fault injected
  has_l       bool, frequent hot water cycle injected

  from final_test import run_all
  run_all(homes)
"""
import numpy as np, pandas as pd
import detect

MAX_FPR, MIN_RECALL = 0.02, 0.60


def score_homes(homes):
    """One row per home. For every score, higher means more likely faulty."""
    rows = []
    for h in homes:
        idx = h["load"].index
        weeks = (idx[-1] - idx[0]).total_seconds() / (7 * 86400)
        _, blocks = detect.immersion_blocks(h["load"], idx, h["meta"])
        n = np.array([b[1] for b in blocks], dtype=int)
        r = dict(system_id=h["system_id"], has_i=bool(h["has_i"]), has_l=bool(h["has_l"]),
                 hot_water=-detect.dhw_spikiness(h["load"], idx, h["meta"]))
        for m in (2, 3, 4):                      # minimum run of 1.0, 1.5 or 2.0 hours
            r[f"heater_{m/2:.1f}h"] = (n >= m).sum() / weeks
        rows.append(r)
    return pd.DataFrame(rows)


def pick(train, y, cols):
    """Best training recall with at most MAX_FPR of healthy training homes flagged."""
    best = (-1.0, 1.0, None, None)
    for c in cols:
        healthy, faulty = train.loc[~train[y], c], train.loc[train[y], c]
        for t in np.unique(train[c]):
            fpr = (healthy >= t).mean()
            if fpr > MAX_FPR:
                continue
            rec = (faulty >= t).mean()
            if (rec, -fpr) > (best[0], -best[1]):
                best = (rec, fpr, c, t)
    return best[2], best[3]


def held_out(S, y, cols, k=6, repeats=10):
    """Share of repeats in which each home is flagged while its system is held out."""
    S = S.dropna(subset=cols).reset_index(drop=True)
    flags, chosen = np.zeros(len(S)), []
    for seed in range(repeats):
        systems = S.system_id.unique().copy()
        np.random.default_rng(seed).shuffle(systems)
        for fold in np.array_split(systems, k):
            te = S.system_id.isin(fold)
            c, t = pick(S[~te], y, cols)
            chosen.append((c, t))
            if c is not None:
                flags[te.values] += (S.loc[te, c] >= t).values
    S["flag"] = flags / repeats
    return S, pd.DataFrame(chosen, columns=["score", "cutoff"])


def rates(S, y):
    return S.loc[~S[y], "flag"].mean(), S.loc[S[y], "flag"].mean()


def interval(S, y, n=2000, seed=0):
    """95% interval, resampling whole systems because homes on one system are not independent."""
    g = S.assign(h=~S[y], f=S[y], hf=S.flag * ~S[y], ff=S.flag * S[y])
    g = g.groupby("system_id")[["h", "f", "hf", "ff"]].sum().values.astype(float)
    b = g[np.random.default_rng(seed).integers(0, len(g), (n, len(g)))].sum(axis=1)
    return (np.nanpercentile(b[:, 2] / b[:, 0], [2.5, 97.5]),
            np.nanpercentile(b[:, 3] / b[:, 1], [2.5, 97.5]))


def report(S, y, cols, name):
    H, chosen = held_out(S, y, cols)
    fpr, rec = rates(H, y)
    cf, cr = interval(H, y)
    ok = fpr <= MAX_FPR and rec >= MIN_RECALL
    n_sys = H.loc[~H[y], "system_id"].nunique()
    print(f"\n=== {name} ===")
    print(f"homes {len(H)}, systems {H.system_id.nunique()}")
    print(f"held-out false alarm rate {fpr:.1%}  (95% {cf[0]:.1%} to {cf[1]:.1%})")
    print(f"held-out recall           {rec:.1%}  (95% {cr[0]:.1%} to {cr[1]:.1%})")
    print(f"with {n_sys} healthy systems, even zero false alarms only shows the rate is below about {3/n_sys:.1%}")
    print("chosen on training systems:")
    for c, g in chosen.groupby("score", dropna=False):
        print(f"  {c}: {len(g)}/{len(chosen)} folds, median cutoff {g.cutoff.median():.2f}")
    print("share of alerts that are correct, if this many homes have the fault:")
    for p in (.02, .05, .10, .20):
        d = p * rec + (1 - p) * fpr
        print(f"  {p:.0%}: " + (f"{p * rec / d:.0%}" if d else "n/a"))
    bad = H[~H[y]].groupby("system_id").flag.agg(["mean", "size"])
    bad = bad[bad["mean"] > 0].sort_values("mean", ascending=False)
    print("healthy systems with false alarms (inspect these by hand):")
    print(bad.head(10).round(2).to_string() if len(bad) else "  none")
    print("VERDICT:", "PASS" if ok else "FAIL")
    return dict(check=name, fpr=fpr, recall=rec, passed=ok, homes=H)


def run_all(homes):
    S = score_homes(homes)
    heater = [c for c in S if c.startswith("heater_")]
    return [report(S, "has_i", heater, "Backup heater stuck on"),
            report(S, "has_l", ["hot_water"], "Hot water cycle too frequent")]
