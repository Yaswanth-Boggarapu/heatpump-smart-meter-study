import numpy as np, pandas as pd, hp_synth, background, faults, detect

def cohort(n=60, days=150, seed=7):
    R = np.random.default_rng(seed); rows = []
    for i in range(n):
        r = np.random.default_rng(seed*1000+i)
        hl = R.uniform(90, 200); fixed = R.random() < .5
        ev = R.random() < .35; solar = R.random() < .25
        t = hp_synth.weather(days=days, seed=seed*1000+i)
        hp = hp_synth.heat_pump(t, heat_loss=hl, flow_mode="fixed" if fixed else "wc", seed=seed*1000+i)
        truth_i = np.zeros(len(hp), bool); truth_l = np.zeros(len(hp), bool)
        has_i = R.random() < .40; has_l = R.random() < .30
        if has_i: hp, truth_i = faults.stuck_immersion(hp, r)
        if has_l: hp, truth_l = faults.legionella_overfrequency(hp, r)
        bg = background.household(hp.index, seed=seed*1000+i, ev=ev, solar=solar)
        whole = hp.elec + bg
        rows.append(dict(id=i, hl=hl, fixed=fixed, ev=ev, solar=solar, has_i=has_i, has_l=has_l,
                         hp=hp, bg=bg, whole=whole, ti=truth_i, tl=truth_l,
                         spf=hp.heat.sum()/hp.elec.sum(),
                         spf_space=hp.space_heat.sum()/hp.space_elec.sum()))
    return rows

def main():
    C = cohort()
    meta = {"dhw_window": (16, 17)}
    TP=FP=FN=0; home_tp=home_fp=home_fn=home_tn=0; leg=[]; spf_rows=[]
    for c in C:
        idx = c["hp"].index
        det, blocks = detect.immersion_blocks(c["whole"], idx, meta)
        TP += int((det & c["ti"]).sum()); FP += int((det & ~c["ti"]).sum()); FN += int((~det & c["ti"]).sum())
        weeks = (idx[-1]-idx[0]).days/7
        rate = len(blocks)/weeks                        # blocks per week, not raw slots
        flagged = rate >= meta.get("block_rate_thresh", 2.0)
        if flagged and c["has_i"]: home_tp += 1
        elif flagged and not c["has_i"]: home_fp += 1
        elif not flagged and c["has_i"]: home_fn += 1
        else: home_tn += 1
        spike = detect.dhw_spikiness(c["whole"], idx, meta)
        leg.append((c["has_l"], spike))
        slope, inter, base = detect.degree_day_slope(c["whole"], c["hp"].t_out, idx)
        heat_per_hdd = c["hl"]*24/1000
        spf_est = heat_per_hdd/slope if slope and slope > 0 else np.nan
        spf_rows.append((c["spf_space"], spf_est, c["ev"], c["solar"], base))

    p = TP/max(TP+FP,1); r = TP/max(TP+FN,1)
    import collections
    print("=== Discrete signature: stuck immersion (half-hour slots) ===")
    print(f"precision {p:.2f}  recall {r:.2f}  (TP {TP} FP {FP} FN {FN})")
    print(f"home-level: TP {home_tp} FP {home_fp} FN {home_fn} TN {home_tn}"
          f"  precision {home_tp/max(home_tp+home_fp,1):.2f} recall {home_tp/max(home_tp+home_fn,1):.2f}")

    L = pd.DataFrame(leg, columns=["has", "spike"]).dropna()
    print("\n=== Discrete signature: legionella overfrequency (hot-water spikiness p95/p50) ===")
    print(f"faulty homes median {L[L.has].spike.median():.2f}   healthy homes median {L[~L.has].spike.median():.2f}")
    best=(0,None)
    for thr in np.arange(1.4, 3.0, .05):
        f = L.spike < thr                                  # flat distribution = fault
        pr = (f & L.has).sum()/max(f.sum(),1); rc = (f & L.has).sum()/max(L.has.sum(),1)
        if pr+rc > best[0]: best=(pr+rc,(thr,pr,rc))
    thr,pr,rc = best[1]
    print(f"best threshold spikiness < {thr:.2f} -> precision {pr:.2f} recall {rc:.2f}")

    S = pd.DataFrame(spf_rows, columns=["true", "est", "ev", "solar", "base"]).dropna()
    err = (S.est - S.true)
    print("\n=== Slope inference: SPF from whole-home degree-day slope ===")
    print(f"n {len(S)}  fitted base temp median {S.base.median():.1f}C  median error {err.median():+.2f}  MAE {err.abs().mean():.2f}  within 0.5: {(err.abs()<=.5).mean():.0%}")
    print(f"  no EV/solar: MAE {err[~(S.ev|S.solar)].abs().mean():.2f}   with EV: MAE {err[S.ev].abs().mean():.2f}")

    print("\n=== Kill criteria ===")
    print(f"  discrete usable (home precision>=0.8 and recall>=0.7): {home_tp/max(home_tp+home_fp,1)>=.8 and home_tp/max(home_tp+home_fn,1)>=.7}")
    print(f"  SPF band usable (>=70% within 0.5): {(err.abs()<=.5).mean()>=.7}")

main()
