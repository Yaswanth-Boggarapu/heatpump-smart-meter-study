"""Inject known faults at known times. Returns the modified hp frame and a truth mask."""
import numpy as np, pandas as pd

def stuck_immersion(hp, rng, kw=3.0, per_week=4, hours=(1.0, 2.0)):
    idx = hp.index; hod = idx.hour.values + idx.minute.values/60
    truth = np.zeros(len(idx), bool); add = np.zeros(len(idx))
    nweeks = int((idx[-1]-idx[0]).days/7)+1
    for w in range(nweeks):
        for _ in range(rng.poisson(per_week)):
            d = w*7 + rng.integers(0, 7)
            start = rng.uniform(4, 23); dur = rng.uniform(*hours)
            m = (hp.day.values == d) & (hod >= start) & (hod < start+dur)
            add[m] += kw*0.5; truth |= m
    out = hp.copy(); out["elec"] = out["elec"] + add
    return out, truth

def legionella_overfrequency(hp, rng, every_days=1):
    """Extra high-temp DHW reheat far more often than the weekly minimum."""
    idx = hp.index; hod = idx.hour.values + idx.minute.values/60
    slot = (hod >= 16) & (hod < 17)
    truth = slot & (hp.day.values % every_days == 0) & (idx.dayofweek.values != 6)
    out = hp.copy(); out.loc[truth, "elec"] += rng.uniform(.55, .85, truth.sum())
    return out, np.asarray(truth)
