# What a half-hourly smart meter file can and cannot tell you about a heat pump

Short version: with the approaches tested here, not enough to justify alerting a householder. Two fault checks and one efficiency estimator all missed bars that were written down before the final scoring run.

The setting is the file an Irish household can download from its smart meter: whole-home electricity every 30 minutes, with no separate heat pump circuit and no heat meter. The question was whether three things could be recovered from that file alone: a backup immersion heater stuck on, a hot-water legionella cycle running far too often, and seasonal efficiency (SPF).

## Final test

The pass rule was fixed in advance. A check had to flag no more than 2% of healthy homes while catching at least 60% of faulty ones, with cutoffs selected only on training systems and scored on systems held out from that selection.

| Check | Healthy homes flagged | Faulty homes caught | Outcome |
|---|---|---|---|
| Backup heater stuck on | 2.5% (95% interval 0.0 to 6.8) | 32.6% (24.3 to 40.3) | Fail |
| Hot-water cycle too frequent | 3.6% (0.6 to 7.6) | 52.1% (39.9 to 63.6) | Fail |

Efficiency failed earlier and by a wider margin. Estimating SPF from the whole-home file put only 21% of systems within 0.5 of their metered SPF, with mean absolute error 1.26. The mechanism is structural: heat demand rises as it gets colder while efficiency falls, so electricity climbs faster than heat output and a temperature-slope ratio understates true SPF. On clean heat-pump-only data the slope ratio had a median of 2.52 against a median true SPF of 4.02. Correcting by a stable bias factor helped the clean ratio but made the whole-home estimator worse, because declared heat loss was already inflating it.

## Why an early result looked much better

![Share of alerts that are correct as the fault becomes more common, for the early heater check and both final checks](results/prevalence_chart.png)

An earlier heater check reported 86% precision and 99% recall. That precision was measured in a test set where the fault had been planted in about 41% of homes, and 11.3% of healthy homes were flagged. Precision depends on how common the fault really is, which is unknown. At an illustrative 5% prevalence, only about 32% of those early alerts would have been correct.

For the final, stricter checks, the share of alerts that would be correct at different assumed prevalence is:

| Assumed share of homes with the fault | Heater alerts correct | Hot-water alerts correct |
|---|---|---|
| 2% | 21% | 23% |
| 5% | 41% | 43% |
| 10% | 60% | 62% |
| 20% | 77% | 78% |

These prevalence values are scenarios, not estimates. Reporting the false-alarm rate alongside recall avoids hiding that dependence.

## What got in the way

Normal heat pump operation can imitate a resistive heater in half-hourly data. One healthy system, 153, was flagged in every held-out repeat and accounted for 3.0 of the 3.9 units of healthy-home flag mass, about 77% of heater false alarms. Inspection showed long compressor runs: median block start 09:30, median duration 1.5 hours, and sustained high-power episodes with median COP 3.03, where a resistive element would sit near 1. It was not hidden backup-heater use; backup and immersion electricity were excluded from that system's metering by selection. Removing system 153 and rerunning would be tuning to the test set, so it stays in.

Cooking is the other confounder. In the earlier block analysis, 52% of false-positive blocks started between 17:00 and 20:30, compared with 8% of true-positive blocks, and evening false positives were dominated by the simulated household background rather than the heat pump. Ovens are resistive rectangles of similar size and duration to an immersion heater.

Fault duration also matters. The simulated heater faults ran about 1 to 2 hours, roughly four times a week, so many sat near the final cutoff of about 2.4 long runs per week. Longer or more frequent real faults would be easier to catch; shorter ones would be harder. Recall numbers are therefore statements about these simulated faults, not about every real fault.

## Data and method

- 54 MID-metered heat pump systems, 151 days each, 1 November 2025 to 31 March 2026.
- Heat pump electricity and heat output are real monitored traces. The rest of each home's electricity use is simulated, because no Irish whole-home background dataset was available in time.
- Faults were injected into the real traces. No confirmed naturally faulty systems were available.
- Five replicates produced 270 test homes from the 54 systems. The independent count is 54, not 270, and homes built from the same system were always kept in the same fold.
- Cutoffs were chosen on training systems only, using grouped 6-fold splits repeated 10 times. Intervals resample whole systems.
- The cohort is enthusiast-biased and mostly UK-based, with median true SPF 4.02. It represents the healthy, well-monitored end of the distribution.

## Limits

This study does not prove detection is impossible. It shows these methods, on simulated faults added to 54 healthy-end systems with simulated household background, did not meet a pre-set product bar. With only 54 systems, even zero false alarms would only bound the true false-alarm rate below about 5.6%. Real background load, real fault shapes, and a less selected cohort could move every number.

The pass rule was fixed before the final run, but earlier exploration used the same 54 systems, including an earlier attempt at a 2% false-alarm limit. This is not a fully independent test.

The honest product conclusion is to stop: do not send householders to an engineer on the strength of these checks. If a future version ever alerts, the first step should be a free check, such as whether the immersion switch is on or what the legionella schedule is set to.

## Reproducing

Large raw extracts are not committed. `extract_hpm.py` downloads the same 60 systems used here, listed in `system_ids.csv`; 54 of them pass the completeness filter. `data/README.md` documents selection and gaps. If a system has left the public list, the script stops and names it.

Run the scripts in this order, because later ones read files written by earlier ones:

```
pip install -r requirements.txt
python extract_hpm.py          # download the heat pump data
python run_real.py             # first checks on real traces
python run_followups.py        # SPF bias, hot-water cutoff, false-alarm blocks
python run_prevalence_fpr.py   # prevalence and false-alarm analysis
python run_final_test.py       # final pre-specified test
python make_chart.py           # chart, from the committed scores
```

New outputs go to `data/`. The committed copies in `results/` are the ones reported here. `make_chart.py` works without downloading anything. `results/RESULTS-real-swap.md` is the working log from before the final test.

## Data credit

Heat pump data: [HeatpumpMonitor.org](https://heatpumpmonitor.org) community contributors, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Modified: simulated household background and simulated faults were added, and systems were filtered as described in `data/README.md`.
