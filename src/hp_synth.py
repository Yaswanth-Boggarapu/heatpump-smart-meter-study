"""Stand-in heat pump + Irish weather. Replaced by real HeatpumpMonitor traces when the extract lands.
Only exists so the harness can be tested before real data arrives."""
import numpy as np, pandas as pd

HH = 48  # half-hours per day

def weather(start="2025-11-01", days=150, seed=0):
    r = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=days*HH, freq="30min")
    doy = idx.dayofyear.values
    hod = idx.hour.values + idx.minute.values/60
    seasonal = 9.5 - 5.0*np.cos(2*np.pi*(doy-15)/365)      # Irish winter, mild
    daily = 2.2*np.sin(2*np.pi*(hod-9)/24)
    synoptic = np.repeat(r.normal(0, 2.4, days), HH)        # weather systems persist
    return pd.Series(seasonal + daily + synoptic + r.normal(0, .4, len(idx)), index=idx, name="t_out")

def heat_pump(t_out, heat_loss=180, flow_mode="wc", setback=True, seed=0):
    """heat_loss: W per degree K. flow_mode: 'wc' weather compensated, 'fixed' 50C."""
    r = np.random.default_rng(seed)
    idx = t_out.index
    hod = idx.hour.values + idx.minute.values/60
    base = 19.0 - (3.0 if setback else 0.0)*((hod < 6.5) | (hod > 23))
    demand_kw = np.clip((base - t_out.values) * heat_loss/1000, 0, None)
    t_flow = np.full(len(idx), 50.0) if flow_mode == "fixed" else np.clip(28 + 0.75*(19-t_out.values), 28, 50)
    # COP: fraction of Carnot, degrades with lift
    lift = np.clip(t_flow - t_out.values, 5, None)
    cop = np.clip(0.42 * (t_flow+273.15)/lift, 1.3, 5.6)
    space_heat = demand_kw * 0.5                            # kWh per half hour
    space_elec = space_heat / cop
    # domestic hot water: one reheat late afternoon, legionella weekly
    dhw_heat = np.zeros(len(idx)); day = (idx - idx[0]).days.values
    dhw_slot = (hod >= 16) & (hod < 17)
    dhw_heat[dhw_slot] = r.uniform(1.1, 1.8, dhw_slot.sum())
    leg = dhw_slot & (idx.dayofweek.values == 6)
    dhw_heat[leg] += 1.6
    dhw_elec = dhw_heat / np.clip(0.42*(323.15)/np.clip(55-t_out.values,5,None), 1.1, 3.2)
    return pd.DataFrame({"t_out": t_out.values, "heat": space_heat+dhw_heat,
                         "elec": space_elec+dhw_elec, "space_heat": space_heat, "space_elec": space_elec,
                         "t_flow": t_flow, "day": day}, index=idx)
