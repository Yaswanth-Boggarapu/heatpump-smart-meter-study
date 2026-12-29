"""Synthetic Irish household background load, 30-min kWh. Stands in for CER traces until ISSDA access lands.
Deliberately spiky: smooth averages would make detection look easier than it is."""
import numpy as np, pandas as pd
HH = 48

def household(idx, seed=0, ev=False, solar=False):
    r = np.random.default_rng(seed)
    n = len(idx); hod = idx.hour.values + idx.minute.values/60
    dow = idx.dayofweek.values; days = (idx - idx[0]).days.values; nd = days.max()+1
    scale = r.uniform(0.75, 1.5)
    load = np.full(n, 0.055) * scale * r.uniform(.85, 1.15, n)          # standby / fridge
    load += 0.16*scale*np.exp(-0.5*((hod-19.5)/1.8)**2)                  # evening lights+TV
    for d in range(nd):
        m = days == d
        wk = dow[m][0] >= 5
        for _ in range(r.integers(3, 7)):                                # kettle
            s = r.uniform(7 if not wk else 9, 22.5)
            load[m & (np.abs(hod - s) < .25)] += r.uniform(.12, .22)
        if r.random() < .85:                                             # oven / hob
            s = r.uniform(17, 20); dur = r.uniform(.5, 1.5)
            load[m & (hod >= s) & (hod < s+dur)] += r.uniform(.6, 1.1)
        if r.random() < .6:                                              # washer / dishwasher
            s = r.uniform(8, 22); load[m & (hod >= s) & (hod < s+1.0)] += r.uniform(.3, .55)
        if r.random() < .35:                                             # electric shower
            s = r.uniform(6.5, 9); load[m & (np.abs(hod - s) < .25)] += r.uniform(1.2, 2.4)
        if ev and r.random() < .55:                                      # 7 kW EV, night window
            s = r.uniform(23, 24+4) % 24; dur = r.uniform(2, 4.5)
            w = ((hod - s) % 24) < dur
            load[m & w] += 3.5
    if solar:                                                            # reduces daytime import
        pv = 1.5*np.clip(np.sin(np.pi*(hod-8)/9), 0, None)*r.uniform(.3, 1.0, n)
        load = np.clip(load - pv*0.5, 0.02, None)
    return pd.Series(load, index=idx, name="background")
