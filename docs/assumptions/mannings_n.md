# Manning's Roughness Coefficient — Declared Assumptions

## Value used in production: n = 0.035

Applied to: Engine 2 time-to-impact calculation (`backend/app/services/engine2/time_to_impact.py`)

## Basis

Manning's n = 0.035 is the published value for natural stream channels with:
- Some weeds and stones
- Irregular banks
- Moderate sinuosity

This matches conditions on the Nairobi River, Ngong River, and Mathare River
based on available field descriptions.

## Source

Chow, V.T. (1959). Open Channel Hydraulics. McGraw-Hill, New York.
Table 5-6: Natural streams — minor streams, top width at flood stage < 30m.
Category: "Clean, winding, some pools and shoals" → n = 0.035 to 0.050.
We use the lower bound (0.035) for the optimistic estimate.

## How it affects output

Time-to-impact range:
  - Optimistic (n=0.035, full velocity): time_window_low_h
  - Conservative (n=0.035, velocity × 0.5): time_window_high_h

The conservative estimate applies a 50% velocity reduction to account for
debris, vegetation, and reduced channel capacity during flood conditions.
This is declared in every API response that returns a time window.

## Calibration plan (post-hackathon)

Time-to-impact estimates should be calibrated against documented flood
event records (OCHA, Kenya Red Cross) once historical data is assembled.
Calibration will produce site-specific n values per river segment.

## Declared limitation

Manning's equation applied to a 10m DEM produces a simplified estimate.
The output is a range, not a precise forecast. This is stated explicitly
in all API responses and dashboard displays.
