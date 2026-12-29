# Real-data swap results, 2026-12-29

> Working log from before the final test. Both fault checks later failed it, so the
> PASS and verdict lines below are out of date. See the main README for the conclusion.

Real HeatpumpMonitor traces (54 kept systems, 151 days, 2025-11-01 to 2026-03-31)
+ synthetic background (CER still pending) + harness fault injection.
Detectors see whole-home only. Thresholds fixed from synthetic harness.
5 replicates (seeds 7/17/27/37/47), faults/background re-randomised per replicate.
Pooled n = 270 home-replicates. Seed 7 mirrors the synthetic run.

Synthetic harness verified locally first, exact: immersion home P1.00 R1.00,
legionella P1.00 R0.94 at thr 1.50, SPF MAE 1.04, 15% within 0.5.

## Results pooled (seed 7 in brackets)

| Claim | Real-swap result | Kill criterion P>=0.8, R>=0.7 |
|---|---|---|
| Stuck immersion, >=2.0 blocks/wk | P0.86 R0.99 (seed7 P0.83 R1.00), slot P0.53-0.63 R0.58-0.63 | PASS |
| Legionella, spikiness <1.50 fixed | P0.92 R0.46 (seed7 P0.90 R0.53) | FAIL on recall |
| SPF degree-day slope, declared heat loss | MAE 1.26, median err -0.86, 21% within 0.5 | FAIL |
| SPF clean HP-only slope ratio, n=54 | MAE 1.41, median err -1.37, 2% within 0.5, ratio med 2.52 vs true SPF med 4.02 | FAIL, structural |

Immersion block rates: faulty median 3.08/wk, healthy median 0.56/wk, but healthy
tail reaches 5.23/wk. False positives concentrate in a few real systems
(153, 451, 555 flagged in most replicates): real heat pumps themselves produce
rectangular high-power blocks (DHW reheat, on/off cycling) that the synthetic
generator did not. Precision 0.86 not 1.00 is the real-data cost.

Legionella: healthy spikiness median 2.4-2.8 on real traces vs 1.75 synthetic;
faulty median ~1.5 vs 1.2 synthetic. The fixed 1.50 threshold is too strict for
real DHW noise. Sweep (retuning on test data, hypothesis only): thr 1.8 gives
P0.82 R0.86 pooled. That threshold needs validation on held-out homes before any
claim. Stratified Disabled vs Weekly legionella frequency: similar P/R, the
window noise dominates the declared schedule.

SPF: structural bias confirmed on real data with no background at all. Clean
heat/elec slope ratio median 2.52 against true SPF median 4.02, understates by
about 37%, only 2% within 0.5. Drop SPF-from-slope permanently.

## Caveats
Background is still synthetic; CER swap may move immersion precision again
(real ovens, showers, storage heaters). DHW window assumed 16:00-17:00.
Enthusiast-biased, mostly UK systems. Declared heat loss adds SPF error on top
of the structural bias. Threshold sweep is not validation.

## Verdict
Discrete immersion detection survives real traces at fixed threshold.
Legionella signal exists (healthy/faulty medians separate) but the synthetic
threshold does not transfer; recalibrate on a training split, validate held-out.
SPF slope is dead on mechanism, now on real data too.

## Follow-ups 2026-12-29 (analysis.py, run_followups.py)

**Honest limit, next to the results:** every fault in this spike is injected.
The detector has never met a naturally faulty system, and a cohort with median
true SPF 4.02 is the healthy end of the distribution by construction. That is
the limit of what this spike can prove, regardless of CER or tuning.

### 1. SPF bias factor: stable on clean data, does not transfer to the HDF estimator
Flow temperature pulled from HeatpumpMonitor public API (`heatpump_flowT`,
30-min, same 54 systems/season, CC BY 4.0; raw coverage median ~100%, min
91.1%). n=54. Bias (slope_ratio/true SPF, base 18C): median 0.661, IQR
0.612-0.691, sd 0.067, range 0.474-0.780. Corrected by median factor,
in-sample MAE 0.32, 74% within 0.5; held-out grouped 6-fold x10 seeds MAE
mean 0.32 (fold range 0.13-0.51), within-0.5 mean 73%; leave-one-system-out
MAE 0.32, 74% within 0.5, max err 1.22. Residual sd 0.42, 10-90pct -0.56
to +0.45. Correlation bias vs flow temp is weak, not the synthetic +0.99:
all-slot mean r=-0.10 (p=0.46), running-only r=+0.26 (p=0.056),
heat-weighted r=+0.26 (p=0.059, median 33.5C, IQR 32.1-35.0, range
27.6-44.5), declared design flow r=+0.18 (p=0.21), outdoor r=+0.23 (p=0.09).
Regression bias~heat-weighted flow: +0.0054/C, predicted bias 0.65 at 33.5C,
0.74 at 50C, 0.77 at 55C, but only 6 systems exceed 38C heat-weighted, so
extrapolation to fixed-high-flow faulty systems is untested.
Verdict: corrected SPF band is a candidate ONLY for the clean heat-pump-only
slope ratio, which an HDF does not provide. Applied to the actual product
estimator (whole-home slope + declared heat loss), dividing by 0.661 makes
it worse: MAE 1.26 -> 1.48, within-0.5 stays 21%, median estimate 3.03 ->
4.59 vs true 4.02, because declared heat loss already inflates the estimate
~21% above the clean slope ratio. SPF-from-HDF stays dead unless heat loss
and background slope are separately pinned down.

### 2. Legionella grouped CV: sweep result survives held-out systems
Grouped by system, threshold chosen on train folds only, 6 folds x 10 CV
seeds, pooled 5 injection replicates (270 rows, 54 systems, 29% faulty).
Threshold median 1.87, range 1.78-1.97. Held-out precision mean 0.80
(fold sd 0.14, range 0.57-1.00), recall mean 0.86 (sd 0.10, range
0.50-1.00). Per-seed means: P 0.77-0.82, R 0.84-0.89 (sd across seeds
0.02 each). Single-replicate sensitivity (seed 7, 54 rows): threshold
median 1.75, P mean 0.86 sd 0.24, R mean 0.83 sd 0.25, fold range 0-1,
the expected small-fold variance. Near the sweep's 0.82/0.86, so not just
fitting noise, subject to injected-fault and synthetic-background limits.

### 3. Immersion false positives: two clusters, not scattered
10,444 blocks pooled: TP 5,704, FP 4,740, block precision 0.55 (home-level
P0.86 R0.99 unchanged). FP hour median 18:00 vs TP 13:00; 52% of FP start
17:00-20:30 vs 8% of TP. Cooking-window FP are synthetic-background
dominated (bg median 2.52 kW vs heat-pump 0.89 kW, bg dominant in 85%):
ovens. Non-cooking FP are real heat-pump rectangles (heat-pump median
3.08 kW, bg 0.14 kW, bg dominant 3%), duration median 1.0h vs TP 1.5h,
excess median 2.83 kW vs TP 3.13 kW. FP concentrate: top 3 systems 26% of
FP blocks, top 5 37%; home-level FP are 18/270 home-replicates from only
6 systems (555, 451, 153, 752, 243, 662). Descriptive what-ifs (retuning
on test, hypothesis only): excluding 17:00-20:30 blocks from the rate gives
home P0.87 R0.86; duration>=1.5h only gives P0.96 R0.63 (recall fails).
Product framing (corrected below, prevalence section): precision 0.86 at
~41% planted prevalence is NOT 1 false alarm in 7 in the real world. Healthy
FPR is 0.113; at 5% true prevalence only ~32% of alerts are correct. Never
send people straight to a EUR140-260 engineer visit; free immersion-switch
check first. CER background may move the cooking cluster either way.

## Prevalence correction + FPR<=2% thresholds + FP systems (2026-12-29, run_prevalence_fpr.py)

**Count 54 systems, not 270.** 270 rows = 54 systems x 5 injection/background
replicates reusing the same real traces. Pooled counts overstate certainty;
system-level heterogeneity dominates. Report false-alarm rate (FPR, share of
healthy homes flagged), not just precision, because precision depends on the
planted prevalence (~41% immersion, ~29% legionella), far above any plausible
real rate. Adjusted precision = recall*p / (recall*p + FPR*(1-p)).

| Check | Recall | Healthy-home FPR | Adj. precision at 40% / 10% / 5% / 2% prevalence |
|---|---|---|---|
| Immersion >=2.0 blocks/wk (TP110 FP18 FN1 TN141 pooled replicates) | 0.991 | 0.113 (18/159) | 85% / 49% / 32% / 15% |
| Legionella grouped-CV operating point (held-out P0.80 R0.86 at 29% prev.) | 0.86 | 0.087 implied | 87% / 52% / 34% / 17% |
| Legionella pooled spike<1.87 (check, TP70 FP18 FN8 TN174) | 0.897 | 0.094 | 86% / 52% / 34% / 16% |
| Legionella fixed spike<1.50 | 0.462 | 0.016 | 95% / 77% / 61% / 38% |

So "1 false alarm in 7" (precision 0.86 at planted prevalence) is misleading:
at 5% true prevalence only about 1 alert in 3 is correct for either check at
its current operating point. Product rule: **never send people straight to an
engineer (EUR140-260 visit). First suggest a free check, e.g. is the immersion
switch on / what is the legionella schedule set to.** SPF-from-HDF is dropped
for good (see bias-factor section above; correction makes HDF estimator worse).

### Thresholds chosen on training systems only, target healthy FPR <=2%
Grouped 6-fold by system x 10 CV seeds, most sensitive threshold meeting
train FPR<=2%, evaluated held-out. No tuning on test; stop tuning until CER.

- **Immersion block rate: FPR<=2% is not achievable at useful recall.**
  Chosen threshold median 4.85 blocks/wk (IQR 4.85-4.85, range 2.85-4.85),
  pushed up whenever systems 153/451 are in training. Per-seed pooled held-out:
  precision mean 0.66 (range 0.62-0.73), **recall mean 0.07 (0.05-0.13)**,
  FPR mean 0.024 (0.019-0.044); 8/10 seeds pooled FPR<=2%, 83% of folds.
  Fold-level: P mean 0.34 sd 0.43, R mean 0.07 sd 0.13, FPR mean 0.024 sd 0.060
  (range 0-0.269). Healthy tail (153: 4.71-5.23/wk, 451: 3.55-4.62/wk) sits
  above the faulty median 3.08/wk, so rate alone cannot separate at 2% FPR.
  Descriptive pooled sweep: thr 3.0/wk R0.55 FPR0.050; thr 4.85 R0.05 FPR0.013.
  A better statistic (not a higher rate threshold) is needed, or accept ~11%
  FPR with a free first check. Do not tune further until CER background lands.
- **Legionella spikiness: feasible threshold, recall halves, held-out FPR still
  misses target.** Chosen threshold median 1.51 (IQR 1.51-1.57, range 1.51-1.75).
  Per-seed pooled held-out: precision mean 0.86 (0.80-0.89), recall mean 0.53
  (0.50-0.63), FPR mean 0.037 (0.026-0.062); 0/10 seeds pooled FPR<=2%, 60% of
  folds. Fold-level P mean 0.89 sd 0.18, R mean 0.53 sd 0.19, FPR mean 0.039
  sd 0.068 (range 0-0.310): some healthy systems are consistently low-spikiness,
  so a threshold meeting 2% on training systems does not transfer at 2% to
  unseen systems (n=54). At recall 0.53 / FPR 0.037, adjusted precision at 5%
  prevalence is about 43%. Fixed spike<1.50 pooled FPR was 0.016 at recall 0.46.

### Six systems behind the 18 home-level immersion FPs
All six: metering boundary H4, metering_inc_boost=0, metering_inc_immersion=0,
uses_backup_heater=0, legionella_immersion=0 (selection criteria). Real
immersion/backup electricity is therefore NOT in the trace fed to the detector,
so these alerts cannot be "correct" detections of real backup use in this
construction. Raw-trace evidence says compressor, not resistive: sustained
>=1h episodes at >=2kW elec have median COP 2.67-3.49, COP<1.3 share 0% in
five systems and 0.6% in 555. A resistive backup would show COP ~1.
- 153 Finchampstead, Vaillant Arotherm+ 7kW, SPF 3.82, Weekly legionella:
  FP 3/3 healthy reps, healthy rate 4.71-5.23/wk (highest), blocks median
  09:30, 1.5h, excess 3.03kW, HP 2.94kW vs bg 0.17kW (bg-dominant 16%).
  Raw >=2kW: elec 2.55kW, heat 8.22kW, COP 3.03, flow 37.1C. Long compressor
  runs (episodes median 2h), not backup.
- 451 Guildford, Arotherm+ 7kW, SPF 3.23, Weekly: FP 4/4, rate 3.55-4.62/wk,
  blocks 05:30, 1.0h, HP 3.21kW, bg-dominant 5%. Raw COP 2.67, flow 45.7C,
  11.8 episodes/wk. Early-morning high-flow compressor/DHW pattern.
- 555 Chippenham, Grant Aerona HP290 12kW, SPF 2.67 (lowest of six), Weekly:
  FP 5/5, rate 2.38-2.94/wk, blocks 09:00, 1.0h, HP 2.81kW, bg-dominant 10%.
  Raw COP 2.65, flow 47.7C. Genuinely poor efficiency/high flow, but blocks are
  compressor heat (heat 7.05kW), not resistive backup.
- 752 Cardiff, Arotherm+ 10kW, SPF 4.48, Weekly: FP 3/3, rate 2.33-2.80/wk,
  blocks 14:30, 1.0h, HP 3.03kW, bg-dominant 11%. Raw COP 3.55. Efficient
  system, afternoon DHW/compressor rectangles.
- 662 Leeds, Arotherm+ 7kW, SPF 3.48, Weekly: FP 1/1 healthy rep, rate
  3.17/wk, blocks 05:00, 1.0h, HP 2.73kW, bg-dominant 16%. Raw COP 2.83,
  episodes median 3.5h. Only one healthy replicate, weakest evidence base.
- 243 Towcester, Arotherm+ 7kW, SPF 3.68, legionella Disabled: FP 2/3, rate
  1.63-2.10/wk (borderline), blocks 18:00, 1.0h, HP 2.56kW vs bg 1.06kW,
  bg-dominant 30% (highest). Raw COP 2.62. Closest to threshold; synthetic
  evening background contributes most here, CER may move this one either way.

Verdict: no evidence any of the six alerts is a true backup-heater detection.
They are compressor/DHW rectangles (plus synthetic evening load for 243)
that look like immersion blocks in whole-home data. That is the core
false-alarm mechanism, and it will not be fixed by threshold choice alone.
