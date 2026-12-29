"""Extract real HeatpumpMonitor traces for the validation spike swap.
Public API, no login. Data CC BY 4.0 (HeatpumpMonitor.org / OpenEnergyMonitor).
Season: 2025-11-01 to 2026-04-01 (151 days), 30-min averages, watts / degC.

By default this downloads the 60 systems in system_ids.csv, the ones used in the study.
The public list changes over time, so rerunning the original random selection can pick
different systems. Pass --reselect to do that anyway.
"""
import urllib.request, json, time, random, os, sys
import pandas as pd

BASE = "https://heatpumpmonitor.org"
START, END = "01-11-2025", "01-04-2026"
START_TS, END_TS = 1761955200, 1775001600  # 2025-11-01, 2026-04-01 UTC
OUT = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(OUT, exist_ok=True)

def get(url, tries=3):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 heatpump-spike-research"})
            with urllib.request.urlopen(req, timeout=180) as r:
                return json.load(r)
        except Exception as e:
            print("retry", url[:90], e); time.sleep(3 * (a + 1))
    raise RuntimeError(url)

def reselect(systems):
    elig = [d for d in systems
            if d.get("mid_metering") == 1 and d.get("metering_inc_immersion") == 0
            and d.get("metering_inc_boost") == 0 and d.get("uses_backup_heater") == 0
            and d.get("hp_type") == "Air Source" and d.get("data_flag") == 0
            and (d.get("heat_loss") or 0) > 0 and (d.get("floor_area") or 0) > 0
            and d.get("legionella_frequency") in ("Disabled", "Weekly")]
    print("eligible", len(elig))
    random.Random(7).shuffle(elig)

    chosen, checked = [], 0
    for d in elig:
        if len(chosen) >= 60:
            break
        checked += 1
        try:
            av = get(f"{BASE}/timeseries/available?id={d['id']}")["feeds"]
        except Exception as e:
            print(d["id"], "available failed", e); continue
        ok = all(f in av and av[f]["start_time"] <= START_TS and av[f]["end_time"] >= END_TS
                 for f in ("heatpump_elec", "heatpump_heat", "heatpump_outsideT"))
        print(d["id"], d.get("location"), "covers" if ok else "no")
        if ok:
            chosen.append(d)
        time.sleep(0.3)
    print("checked", checked, "chosen", len(chosen))
    return chosen

def fixed(systems):
    ids = pd.read_csv(os.path.join(os.path.dirname(__file__), "system_ids.csv")).system_id
    by_id = {int(d["id"]): d for d in systems}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise SystemExit(f"Systems no longer in the public list: {missing}. "
                         "The study cannot be reproduced exactly without them.")
    return [by_id[i] for i in ids]

systems = get(f"{BASE}/system/list/public.json")
chosen = reselect(systems) if "--reselect" in sys.argv else fixed(systems)

frames, meta = [], []
for d in chosen:
    sid = d["id"]
    cache = os.path.join(OUT, f"raw_{sid}.json")
    if os.path.exists(cache):
        data = json.load(open(cache))
    else:
        data = get(f"{BASE}/timeseries/data?id={sid}&feeds=heatpump_elec,heatpump_heat,heatpump_outsideT"
                   f"&start={START}&end={END}&interval=1800&average=1")
        json.dump(data, open(cache, "w"))
        time.sleep(0.5)
    idx = pd.date_range("2025-11-01", "2026-04-01", freq="30min", inclusive="left", tz="UTC")
    f = pd.DataFrame(index=idx)
    for feed, col in [("heatpump_elec", "elec_w"), ("heatpump_heat", "heat_w"), ("heatpump_outsideT", "t_out")]:
        s = pd.Series({pd.Timestamp(ts, unit="ms", tz="UTC"): v for ts, v in data.get(feed, [])})
        f[col] = s.reindex(idx)
    f["system_id"] = sid
    frames.append(f.reset_index(names="timestamp"))
    meta.append({k: d.get(k) for k in
                 ["id", "location", "hp_manufacturer", "hp_model", "hp_output", "floor_area", "heat_loss",
                  "property", "mid_metering", "metering_boundary_code", "metering_inc_boost",
                  "metering_inc_immersion", "uses_backup_heater", "legionella_frequency",
                  "legionella_immersion", "electric_meter", "heat_meter", "projected_spf",
                  "projected_spf_days", "flow_temp", "UFH", "new_radiators", "old_radiators"]})
    print(sid, "rows", len(f), "elec non-null", int(f.elec_w.notna().sum()),
          "heat non-null", int(f.heat_w.notna().sum()), "t_out non-null", int(f.t_out.notna().sum()))

allf = pd.concat(frames, ignore_index=True)
allf.to_csv(os.path.join(OUT, "hpm_extract_2025-11_2026-03.csv.gz"), index=False, compression="gzip")
pd.DataFrame(meta).to_csv(os.path.join(OUT, "hpm_systems.csv"), index=False)
print("saved", allf.shape, "systems", allf.system_id.nunique())
