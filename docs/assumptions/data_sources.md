# Data Sources — Declared Assumptions and Fallbacks

Every data source used in Hali is documented here with:
- What it provides
- What happens when it is unavailable
- What the system declares to users when a fallback is active

---

## River Gauge Data

### Primary: Kenya Water Resources Authority (WRA)
- URL: waterresources.go.ke
- What it provides: Real-time river stage height in metres per station
- Access: Requires API key — request at waterresources.go.ke
- Known issue: API access may require a formal data sharing agreement

### Fallback: GRDC — Global Runoff Data Centre
- URL: grdc.bafg.de
- What it provides: Historical discharge records used to establish bank-full thresholds
- Limitation: GRDC does not provide live readings — historical data only
- When fallback is active: System declares "gauge data from GRDC historical records — not live reading" on every affected API response

### Bankfull stage thresholds
- Source: WRA historical records per station where available
- Fallback: GRDC median annual maximum discharge
- Stored per station in `river_gauges.bankfull_source` column
- Declared in every risk level output

---

## Rainfall Data

### Primary: Open-Meteo
- URL: api.open-meteo.com
- No API key required for free tier (10,000 requests/day)
- What it provides: Hourly rainfall forecast and past 24h accumulation
- Reliability: High — commercial API with documented uptime

### Secondary: TAHMO
- URL: tahmo.org
- Requires: TAHMO_API_KEY and TAHMO_API_SECRET
- What it provides: Physical station readings from East Africa network
- When used: As cross-check against Open-Meteo or when Open-Meteo is unavailable

### Rainfall thresholds
- Source: Kenya Meteorological Department rainfall return period data
  cross-referenced against OCHA flood event records
- Status: PROVISIONAL where calibration data is unavailable for specific catchments
- Declared in API response when provisional thresholds are applied

---

## Terrain and Flow Modelling

### Primary DEM: Copernicus DEM 10m
- URL: spacedata.copernicus.eu
- Resolution: 10 metres
- Coverage: Global
- Access: Free with registration
- CRS used in computation: EPSG:32737 (UTM Zone 37S — metric)

### Fallback DEM: SRTM 30m
- URL: earthexplorer.usgs.gov
- Resolution: 30 metres
- When used: If Copernicus tile is unavailable or download fails
- Impact: Flow routing is less precise at 30m — time-to-impact range widens
- Declared in API response when SRTM is used instead of Copernicus

### Bathtub inundation model
- Status: Simplified model — NOT a hydraulic simulation
- Does not account for: flow velocity, channel resistance, dynamic routing
- Declared on every inundation extent API response:
  "estimated inundation extent — simplified bathtub model, not a hydraulic simulation"

---

## Satellite Imagery

### Sentinel-2 SR
- Access: Google Earth Engine Python API (free research tier)
- Bands used: B3 (Green), B4 (Red), B8 (NIR), B11 (SWIR)
- Resolution: 10 metres
- Revisit time: 5 days
- Cloud masking: QA60 band
- When unavailable: Blockage detection is skipped for that cycle and logged

### NDVI path proxy threshold
- Value: NDVI < 0.10 used to identify worn paths approaching riverbanks
- Basis: Empirically reasonable for bare soil / compacted path surfaces
- Status: Not calibrated against ground truth — candidates require field verification

---

## Population Data

### WorldPop Kenya 2020 Constrained
- URL: worldpop.org/geodata/summary?id=49785
- File: ken_ppp_2020_constrained.tif
- Resolution: 100 metres
- Alignment: 2019 Kenya census
- Known limitation: Informal settlements are likely undercounted
- Declared on every population estimate:
  "Estimated population from WorldPop Kenya 2020 constrained 100m grid.
   Figures are approximations — informal settlements may be undercounted."

---

## Soil Moisture

### NASA SMAP SPL3SMP
- URL: nsidc.org/data/smap
- Access: NASA EarthData account required (free)
- Resolution: 36 km composite
- Lag: 2-3 day composite — not real-time
- Known limitation: 36km resolution means one multiplier per catchment area — not spatially precise

### Default fallback multiplier
- Value: 1.3 (conservative fixed value)
- Applied when: SMAP download fails or EarthData credentials not configured
- Declared in API response: "runoff_multiplier=1.3 default_assumption_smap_unavailable"

---

## Crossing Point Data

### Formal bridges: OpenStreetMap
- Access: Overpass API (free, no key)
- Coverage: Good for formal vehicular bridges in Nairobi
- Known limitation: Informal footbridges and fords are partially mapped

### Informal crossings: Satellite-derived
- Method: NDVI linear feature detection approaching waterways
- Status: All informal crossings require field verification before entering production database
- Declared on each informal crossing record: structure_type = "informal", notes field declares derivation method

### River width measurement
- Method: Sentinel-2 Band 8 pixel counting at 10m resolution
- Output: Reported as range (min, max) — not a single precise value
- Example: A 12m wide river measured at 10m resolution → river_width_min_m=10, river_width_max_m=15
- Structure recommendations use river_width_max_m for conservative (safer) sizing

### Bank elevations
- Source: Copernicus DEM 10m sampled at crossing coordinates
- Limitation: DEM elevation at a point ≠ precise bank height — terrain smoothing applies

---

## Incident Records

### Sources
- Kenya Red Cross Society incident reports
- OCHA ReliefWeb humanitarian database
- Local news archives

### Known limitation (declared everywhere)
Documented incidents significantly undercount actual crossing incidents in informal
settlements. Many deaths and injuries are never formally recorded. The system
labels all incident counts as "documented incidents only" and includes this note
in every planning output that references incident data.

---

## Alert Delivery

### Primary: Africa's Talking SMS
- Access: africastalking.com — free sandbox for development
- Coverage: Safaricom, Airtel, Telkom Kenya networks
- Known issue: SMS delivery rate decreases during major network congestion —
  which is precisely when flood alerts are most needed. Retry logic (3 attempts,
  5-minute delay) mitigates but does not eliminate this risk.

### Secondary: Africa's Talking WhatsApp
- Requires smartphone with data connection
- Not reliable during network congestion — SMS is always primary

### Future: Africa's Talking USSD (Sprint 8)
- Works on any mobile phone with no data or internet
- Zero-data channel — highest reliability during infrastructure stress
