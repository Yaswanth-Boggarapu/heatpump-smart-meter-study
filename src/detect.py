"""Detectors. See ONLY whole-home 30-min electricity, outdoor temperature and declared metadata.
No heat meter, no heat-pump-only circuit."""
import numpy as np, pandas as pd

def _runs(mask):
    d = np.diff(np.concatenate(([0], mask.view(np.int8), [0])))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))

def immersion_blocks(load, idx, meta, min_slots=2, max_slots=5, flat_tol=.22):
    """A resistive heater is a rectangle. A heat pump modulates with the weather.
    Rectangularity is the discriminator, not size alone."""
    # Use the declared immersion rating: a resistive element draws a known step, not any large step.
    kw = meta.get("immersion_kw", 3.0)
    min_kwh, max_kwh = kw*0.5*0.80, kw*0.5*1.20
    cook_lo, cook_hi = meta.get("cooking_window", (17.0, 20.5))
    hod = idx.hour.values + idx.minute.values/60
    x = load.values
    base = pd.Series(x, index=idx).rolling(97, center=True, min_periods=12).quantile(.25).values
    excess = x - base
    cand = excess > min_kwh
    dhw_lo, dhw_hi = meta.get("dhw_window", (16, 17))
    det = np.zeros(len(x), bool); blocks = []
    for a, b in _runs(cand):
        n = b - a
        if not (min_slots <= n <= max_slots):            # too short = shower, too long = EV
            continue
        seg = excess[a:b]
        if seg.mean() > max_kwh:                          # EV-sized
            continue
        if seg.std() / max(seg.mean(), 1e-6) > flat_tol:  # not flat enough to be resistive
            continue
        if np.all((hod[a:b] >= dhw_lo) & (hod[a:b] < dhw_hi)):   # scheduled hot water, not a fault
            continue
        in_cook = np.mean((hod[a:b] >= cook_lo) & (hod[a:b] < cook_hi)) > .5
        if in_cook and (seg.std()/max(seg.mean(),1e-6) > flat_tol*.6 or n < 3):
            continue                                              # cooking hours: demand stronger evidence
        det[a:b] = True
        blocks.append((idx[a], n))
    return det, blocks

def dhw_spikiness(load, idx, meta):
    """A healthy system reheats hard once a week, so its hot-water window energy is SPIKY.
    Run the legionella cycle daily and the distribution goes FLAT. Ratio is scale-free,
    so it survives differences in household size. Never use a within-home quantile
    threshold here: a fault present on most days moves the threshold with it."""
    lo, hi = meta.get("dhw_window", (16, 17))
    hod = idx.hour.values + idx.minute.values/60
    w = (hod >= lo) & (hod < hi)
    s = pd.Series(load.values[w], index=idx[w]).resample("D").sum().dropna()
    if len(s) < 28: return np.nan
    return float(s.quantile(.95) / max(s.median(), 1e-6))

def dhw_event_rate(load, idx, meta):
    """Count high-temperature reheat events inside the declared hot water window, per week."""
    lo, hi = meta.get("dhw_window", (16, 17))
    hod = idx.hour.values + idx.minute.values/60
    w = (hod >= lo) & (hod < hi)
    s = pd.Series(load.values[w], index=idx[w])
    daily = s.resample("D").sum().dropna()
    if len(daily) < 21: return np.nan, None
    thresh = daily.quantile(.55) + 0.45*(daily.quantile(.95) - daily.quantile(.55))
    hot = daily > thresh
    return float(hot.resample("W").sum().mean()), hot

def degree_day_slope(load, t_out, idx, base_t=None):
    """Daily whole-home kWh regressed on heating degree-days.
    Base temperature is fitted, not assumed: assuming it biases the slope and therefore the SPF."""
    df = pd.DataFrame({"load": load.values, "t": t_out.values}, index=idx)
    d = df.resample("D").agg({"load": "sum", "t": "mean"}).dropna()
    if len(d) < 40: return np.nan, np.nan, np.nan
    cands = [base_t] if base_t else np.arange(12.0, 20.1, 0.5)
    best = (np.inf, np.nan, np.nan, np.nan)
    for b in cands:
        hdd = np.clip(b - d.t.values, 0, None)
        if (hdd > 0.5).sum() < 30: continue
        A = np.vstack([hdd, np.ones(len(hdd))]).T          # every day, so RSS is comparable
        sl, ic = np.linalg.lstsq(A, d.load.values, rcond=None)[0]
        rss = float(((A @ [sl, ic] - d.load.values) ** 2).sum())
        if rss < best[0]: best = (rss, float(sl), float(ic), float(b))
    return best[1], best[2], best[3]
