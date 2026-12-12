# RE-SIZER 2.6.0 – changes after the viva examination

Sizing results are unchanged: the optimizer, the simulation and all costs give
exactly the same designs and numbers as version 2.5.0 (commit d6902dc).
Verified for the Abha case study (61 PV / 0 WT / 6 BAT, 10,153 SAR/yr, RF 90.1 %).

## What changed and why

1. **PV string design (optimizer/system_design.py, new function `pv_array`).**
   Version 2.5.0 expressed the PV power as a current on the 48 V battery bus
   (699 A for 33.55 kWp). In a low-voltage hybrid inverter the PV strings are
   connected to the MPPT inputs at several hundred volts, not to the 48 V bus.
   The new function divides the array into strings (one per MPPT input) and
   checks the inverter limits:
   - N x Voc at the coldest cell temperature  <= maximum DC input voltage (800 V)
   - N x Vmp at the hottest cell temperature   >= lowest MPPT voltage (200 V)
   - N x Vmp at STC                           <= highest MPPT voltage (650 V)
   It also returns the net module area and the gross roof area.
   Result for the case study: 6 strings of 10–11 modules, Voc <= 585 V at 0 °C,
   Vmp 353–461 V, roof area 156 m² net / about 203 m² gross.

2. **Datasheet values in config.py.** PV550 now carries the values of the
   LONGi LR5-72HPH-550M datasheet (Voc, Vmp, Isc, Imp, Voc temperature
   coefficient, dimensions). SYSTEM carries the PV-input limits and the battery
   current limit of the Deye SUN-5/6/8/10/12K-SG04LP3-EU hybrid inverters and
   the design temperatures of the string check. These values are used only by
   the electrical design; they do not change the energy simulation.

3. **Block diagram (static/js/diagram.js).** The PV wire now shows the strings
   at their own DC voltage (for example "6 × 10–11 • ≤ 585 V") and the MPPT
   box its input range (200–650 V). The old "pv_a" value is kept in the API
   for compatibility; a new field "pv_string_a" gives the string current.

4. **APP_VERSION** set to 2.6.0.

Nothing was removed; all existing features and API fields are unchanged.
