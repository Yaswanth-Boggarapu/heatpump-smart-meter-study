# HeatpumpMonitor extract, 2025-11-01 to 2026-04-01

Source: HeatpumpMonitor.org public API (OpenEnergyMonitor), extracted 2026-12-29.
Data licence: Creative Commons Attribution 4.0. Attribution: HeatpumpMonitor.org
community contributors. No login or read key used.

Endpoints: `/system/list/public.json`, `/timeseries/available?id=`,
`/timeseries/data?id=&feeds=heatpump_elec,heatpump_heat,heatpump_outsideT&start=01-11-2025&end=01-04-2026&interval=1800&average=1`.
A browser User-Agent header was required; plain urllib got HTTP 403.

## Files

Large raw extracts are not committed to this repository. Regenerate them with `extract_hpm.py` from the public API, or see `results/` for the small derived tables used in the write-up.

- `hpm_extract_2025-11_2026-03.csv.gz` (8.7 MB): 434,880 rows, 60 systems x 7,248
  half-hours (151 days). Columns: timestamp (UTC), elec_w, heat_w, t_out (degC),
  system_id. elec_w/heat_w are 30-min average watts; kWh per slot = W x 0.5/1000.
- `hpm_systems.csv`: per-system metadata incl. metering flags.
- `real_swap_results.csv`, `real_swap.log`, `extract.log`: swap outputs.

## Selection
From 896 listed systems: MID-metered, air source, metering_inc_immersion=0,
metering_inc_boost=0, uses_backup_heater=0, data_flag=0, heat_loss and floor_area
present, legionella_frequency Disabled or Weekly. 334 eligible, shuffled seed 7,
availability-checked until 60 covered the full season for elec, heat and outsideT.
Mostly UK, 2 Northern Ireland, 1 Netherlands. Enthusiast bias: these are
well-monitored, mostly well-installed systems (median season SPF 4.02 in kept set).

## Gaps and quality
Availability cover does not mean completeness: 6 of 60 dropped in the swap for
<90% joint elec+heat completeness (systems 509 89%, 510 18%, 511 21%, 669 69%,
870 62%, 898 84%). Kept 54. t_out was complete for all 60.
System 587 heat_loss is 5188 (W/K entered where kW expected); converted /1000 in
run_real.py. Declared heat_loss is an estimate, not measured, for most systems.
Metering boundary mostly H4, some H3/H2; immersion/boost excluded by selection,
so elec is heat-pump-only and injected faults are the only immersion signal.
Real DHW schedule and legionella timing are not in the extract; the swap injects
at the harness 16:00-17:00 window, which will not match many real homes.

## Flow temperature extract (follow-up, 2026-12-29)
`hpm_flowT_2025-11_2026-03.csv.gz`: `heatpump_flowT` 30-min averages, same
54 kept systems and season, public API, CC BY 4.0. Raw coverage median
~100%, min 91.1% (system 381). Follow-up outputs: `bias_factor_table.csv`,
`legionella_grouped_cv_folds.csv`, `immersion_blocks.csv`, `followups.log`.
