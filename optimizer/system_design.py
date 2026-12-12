"""Electrical design of one system: inverter size, DC bus voltage, battery bank.

These values do not change the hourly energy balance; they size the power
equipment around the PV / wind / battery quantities chosen by PSO.

Inverter
    required = max( safety_factor x peak load ,  generator kW / max DC/AC ratio )
    (the load term only when there is a battery: without one, a grid-tie
    inverter converts the generator power only and the grid feeds the house)
    rounded UP to a standard size; above the largest standard size identical
    units are put in parallel.

DC bus
    voltage from the inverter power (config.DC_BUS): 12 / 24 / 48 V.

Battery bank (LiFePO4)
    cells in series per pack = V_bus / 3        (4 / 8 / 16)
    pack voltage            = cells x 3.2 V     (12.8 / 25.6 / 51.2 V)
    packs in parallel       = number of batteries chosen by PSO
    bank capacity (Ah)      = nominal kWh x 1000 / pack voltage

PV strings (when the module datasheet values are given in config.py)
    modules per string from the inverter MPPT and maximum DC voltage limits,
    one string per MPPT input; net and gross roof area.

Currents (I = P / V)
    on the DC bus at the full power of ONE inverter unit, at the C-rate limits of the
    battery, and of the PV array and wind turbines at the bus voltage.
"""

import math

from config import DC_BUS, SYSTEM


def generator_kw(design) -> float:
    return (
        design["pv_count"] * design["pv"]["rated_w"] / 1000.0
        + design["wind_count"] * design["wind"]["rated_kw"]
    )


def size_inverter(design) -> dict:
    """Inverter needed by a design (zero when there is no generator)."""
    gen_kw = generator_kw(design)
    peak = design.get("peak_load_kw", 0.0)

    if gen_kw <= 0:
        return {
            "required_kw": 0.0, "unit_kw": 0.0, "units": 0, "rated_kw": 0.0,
            "by_load_kw": 0.0, "by_generator_kw": 0.0, "dc_ac_ratio": None,
        }

    # A hybrid inverter with a battery must be able to supply the whole house
    # from the battery (the dispatch lets the battery cover any deficit). A
    # grid-tie inverter without a battery only converts what the generators
    # produce; the grid feeds the house directly, so the load does not size it.
    with_battery = design.get("battery_count", 0) > 0
    by_load = SYSTEM["inverter_safety_factor"] * peak if with_battery else 0.0
    by_generator = gen_kw / SYSTEM["inverter_max_dc_ac_ratio"]
    required = max(by_load, by_generator)

    sizes = sorted(SYSTEM["inverter_standard_sizes_kw"])
    largest = sizes[-1]

    units = max(1, math.ceil(required / largest - 1e-9))
    per_unit = required / units
    unit_kw = next((s for s in sizes if s >= per_unit - 1e-9), largest)
    rated = units * unit_kw

    return {
        "required_kw": required,
        "unit_kw": unit_kw,
        "units": units,
        "rated_kw": rated,
        "by_load_kw": by_load,
        "by_generator_kw": by_generator,
        "dc_ac_ratio": gen_kw / rated if rated > 0 else None,
    }


def bus_voltage(power_kw: float) -> int:
    for up_to_kw, volts in DC_BUS["voltage_steps"]:
        if power_kw <= up_to_kw:
            return volts
    return DC_BUS["default_voltage_v"]


def pv_array(pv, pv_count, inverter) -> dict | None:
    """PV string design and roof area (needs the module datasheet values).

    The PV array is connected to the MPPT inputs of the hybrid inverter(s) at
    a high DC voltage, NOT directly to the 48 V battery bus. One string is
    connected to each MPPT input. The number of modules per string must keep
        N x Voc(cold)  <= maximum DC input voltage
        N x Vmp(hot)   >= lowest MPPT voltage
        N x Vmp(25 C)  <= highest MPPT voltage
    Returns None when the module has no datasheet values in config.py.
    """
    needed = ("voc_v", "vmp_v", "isc_a", "imp_a", "voc_temp_coeff_per_c")
    if pv_count <= 0 or not all(k in pv for k in needed):
        return None

    t_min = SYSTEM["pv_design_min_cell_c"]
    t_max = SYSTEM["pv_design_max_cell_c"]
    voc_cold = pv["voc_v"] * (1.0 + pv["voc_temp_coeff_per_c"] * (t_min - 25.0))
    # Vmp falls with temperature about as fast as Pmax (conservative)
    vmp_hot = pv["vmp_v"] * (1.0 + pv["temp_coeff_per_c"] * (t_max - 25.0))

    n_min = math.ceil(SYSTEM["inverter_mppt_min_v"] / vmp_hot - 1e-9)
    n_max = min(
        math.floor(SYSTEM["inverter_pv_max_dc_v"] / voc_cold + 1e-9),
        math.floor(SYSTEM["inverter_mppt_max_v"] / pv["vmp_v"] + 1e-9),
    )

    units = max(1, inverter["units"])
    inputs = units * SYSTEM["inverter_mppt_per_unit"]
    strings = max(inputs, math.ceil(pv_count / n_max))
    base, extra = divmod(pv_count, strings)
    lengths = [base + 1] * extra + [base] * (strings - extra)

    area_net = pv_count * pv.get("length_m", 0.0) * pv.get("width_m", 0.0)

    return {
        "module": pv.get("datasheet_model", pv["id"]),
        "strings": strings,
        "modules_per_string_min": min(lengths),
        "modules_per_string_max": max(lengths),
        "allowed_per_string": [n_min, n_max],
        "voc_cold_max_v": round(max(lengths) * voc_cold, 0),
        "vmp_stc_max_v": round(max(lengths) * pv["vmp_v"], 0),
        "vmp_hot_min_v": round(min(lengths) * vmp_hot, 0),
        "string_isc_a": pv["isc_a"],
        "string_imp_a": pv["imp_a"],
        "strings_per_mppt": 1 if strings <= inputs else math.ceil(strings / inputs),
        "mppt_range_v": [SYSTEM["inverter_mppt_min_v"], SYSTEM["inverter_mppt_max_v"]],
        "voltage_ok": (min(lengths) >= n_min and max(lengths) <= n_max),
        "area_net_m2": round(area_net, 1),
        "area_gross_m2": round(area_net * SYSTEM["roof_area_factor"], 0),
    }


def system_design(final) -> dict:
    """Full electrical design of a simulated system (`final` from simulate)."""
    inverter = size_inverter(final)
    battery = final["battery"]

    if inverter["rated_kw"] <= 0:
        return {"dc_bus_v": None, "inverter": inverter, "battery": None,
                "currents": None, "generator_kw": 0.0,
                "peak_load_kw": round(final["peak_load_kw"], 2)}

    v_bus = bus_voltage(inverter["rated_kw"])

    bank = None
    battery_count = final["battery_count"]
    if battery_count > 0:
        cells = round(v_bus / 3.0)
        pack_v = cells * battery["cell_voltage_v"]
        nominal_per_pack = battery["usable_kwh"] / (1.0 - battery["minimum_soc"])
        bank = {
            "chemistry": battery.get("chemistry", ""),
            "cell_voltage_v": battery["cell_voltage_v"],
            "cells_series": cells,
            "pack_voltage_v": round(pack_v, 1),
            "packs_parallel": battery_count,
            "pack_ah": round(nominal_per_pack * 1000.0 / pack_v, 0),
            "bank_ah": round(battery_count * nominal_per_pack * 1000.0 / pack_v, 0),
            "nominal_kwh": round(final["battery_nominal_kwh"], 2),
            "c_rate_charge": battery.get("max_charge_c_rate"),
            "c_rate_discharge": battery.get("max_discharge_c_rate"),
            "max_charge_kw": round(final["max_charge_kw"], 2),
            "max_discharge_kw": round(final["max_discharge_kw"], 2),
            "max_charge_a": round(final["max_charge_kw"] * 1000.0 / pack_v, 0),
            "max_discharge_a": round(final["max_discharge_kw"] * 1000.0 / pack_v, 0),
            "charge_limited_hours": final["charge_limited_hours"],
            "discharge_limited_hours": final["discharge_limited_hours"],
        }

    pv_kw = final["pv_count"] * final["pv"]["rated_w"] / 1000.0
    wind_kw = final["wind_count"] * final["wind"]["rated_kw"]

    array = pv_array(final["pv"], final["pv_count"], inverter)
    unit_battery_a = SYSTEM.get("inverter_battery_current_a", {}).get(
        inverter["unit_kw"]
    )

    return {
        "dc_bus_v": v_bus,
        "generator_kw": round(pv_kw + wind_kw, 2),
        "peak_load_kw": round(final["peak_load_kw"], 2),
        "inverter": {
            "required_kw": round(inverter["required_kw"], 2),
            "by_load_kw": round(inverter["by_load_kw"], 2),
            "by_generator_kw": round(inverter["by_generator_kw"], 2),
            "unit_kw": inverter["unit_kw"],
            "units": inverter["units"],
            "rated_kw": inverter["rated_kw"],
            "dc_ac_ratio": (
                round(inverter["dc_ac_ratio"], 2)
                if inverter["dc_ac_ratio"] is not None else None
            ),
            "safety_factor": SYSTEM["inverter_safety_factor"],
            "max_dc_ac_ratio": SYSTEM["inverter_max_dc_ac_ratio"],
            # datasheet battery current limit of one unit (None = unknown size)
            "battery_current_limit_a": unit_battery_a,
        },
        "pv_array": array,
        "battery": bank,
        "currents": {
            # each inverter unit draws its own current from the bus
            "inverter_dc_a": round(inverter["unit_kw"] * 1000.0 / v_bus, 0),
            # PV power expressed as a current at the battery bus voltage
            # (for comparison only: the PV strings themselves run at the
            # string voltage, see "pv_array")
            "pv_a": round(pv_kw * 1000.0 / v_bus, 0),
            "pv_string_a": array["string_isc_a"] if array else None,
            "wind_a": round(wind_kw * 1000.0 / v_bus, 0),
        },
    }
