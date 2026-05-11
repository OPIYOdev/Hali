# Hali — Declared Limitations

Every limitation in this document is known before it is discovered in
production. Teams that know what their system cannot do are more credible
than teams that discover limitations under pressure.

This document is read during judge Q&A and shared with any city partner
before pilot deployment.

---

## Population Estimates

**Limitation:** All population figures are estimates from WorldPop Kenya
2020 constrained 100m grid. This is not a precise headcount.

**Impact:** Informal settlement populations are likely undercounted.
The true number of people in the flood path may be higher than reported.

**How it is handled:** Every API response and dashboard display that
shows a population number includes the label "estimated population" and
a source note. The word "estimated" is never omitted.

**Mitigating factor:** For prioritisation purposes, relative accuracy
matters more than absolute accuracy. A crossing point with 18,000
estimated people nearby ranks above one with 2,000 — and this ranking
is robust to the undercounting issue.

---

## Time-to-Impact Range

**Limitation:** The time window shown for flood water reaching a
settlement is derived from Manning's equation applied to DEM-derived
channel slope. This is a simplified approximation, not a hydraulic
simulation.

**Impact:** The actual time may fall outside the stated range if:
- The channel is severely blocked with debris (slower than estimated)
- A dam releases water suddenly (faster than estimated)
- The flow path diverts through informal drainage not captured in the DEM

**How it is handled:** Time windows are always displayed as a range
(e.g. "3 to 7 hours"), never a single number. Every response includes
an uncertainty note. The range is deliberately wide enough to reflect
the model's actual precision.

**What is not done:** The system never says "flooding will arrive at
14:35." It says "estimated 3 to 7 hours based on current river levels."

---

## Blockage Detection

**Limitation:** The waterway blockage classifier flags probable
candidates based on Sentinel-2 spectral features. It does not confirm
blockages. The training set is small (~80 samples).

**Impact:** False positives will occur. Some flagged locations will
have no actual blockage when a field crew arrives.

**How it is handled:** Every blockage candidate in the database and
dashboard has status="unverified" until a field team confirms it. The
interface always shows "Probable blockage — field verification required."
The system never says a blockage is confirmed without human verification.

**Confidence threshold:** 0.75. Candidates below this score are not
surfaced to users. This reduces false positives at the cost of missing
some real blockages.

---

## Documented Incidents Undercount

**Limitation:** The incident records in crossing_incidents come from
Kenya Red Cross reports, OCHA ReliefWeb, and local news. In informal
settlements, many crossing incidents are never formally recorded.

**Impact:** A crossing with zero documented incidents may have had
unreported deaths or injuries. The absence of records is not the
absence of risk.

**How it is handled:** Every planning output that references incident
counts includes the note: "Documented incidents only — actual events
in informal settlements likely exceed recorded count."

**Mitigating factor:** The demand score (population proximity and
isolation) captures structural risk independently of incident history.
A crossing with high demand and no recorded incidents still scores high
if population pressure and isolation are extreme.

---

## Structure Recommendations Are Not Engineering Specifications

**Limitation:** The structure type recommendation (footbridge,
single-span vehicular bridge, etc.) is derived from river width and
demand score using a simple decision table. It is a prioritisation
output, not a structural engineering specification.

**Impact:** A recommendation of "single-span vehicular bridge" does
not specify: foundation design, load rating, approach road requirements,
flood clearance height, material specification, or construction cost.

**How it is handled:** Every structure recommendation in the API
response and dashboard includes the disclaimer:
"Structural engineering validation required before construction.
This is a prioritisation tool, not an engineering specification."

**What the recommendation does provide:** It tells a county engineer
which crossing to visit first and what category of structure to assess
for, which is more actionable than no recommendation at all.

---

## Build Cost Not Estimated

**Limitation:** The system does not estimate bridge construction costs.
Construction costs depend on materials, labour, site access, foundation
conditions, and contractor pricing — none of which the system has access to.

**How it is handled:** Cost estimation is explicitly excluded from all
outputs. County engineers are directed to obtain contractor quotes after
using the priority map to identify which crossings to assess.

---

## River Width Measurement Resolution

**Limitation:** River width is measured from Sentinel-2 imagery at 10m
pixel resolution. A river that is 12m wide produces a measurement of
"10-15m" — not a precise single value.

**How it is handled:** Width is always reported as a range
(river_width_min_m, river_width_max_m). Structure recommendations use
river_width_max_m to ensure conservative (safer) sizing.

---

## Informal Crossing Detection Requires Field Verification

**Limitation:** Informal crossing points identified from satellite
imagery via NDVI path detection are candidate locations, not confirmed
crossings. A low-NDVI linear feature approaching a riverbank may be
a path, a drainage channel edge, or a vegetation gap.

**How it is handled:** All satellite-derived informal crossings enter
the database with structure_type="informal" and a note declaring
derivation method. They are not treated as confirmed until a field
team or community mapper verifies the location.

---

## Dam Release Data Is Not Real-Time

**Limitation:** KenGen publishes dam storage levels in periodic reports,
not via a live API. The system ingests dam data via manual entry or
scheduled report parsing — not a real-time feed.

**Impact:** An unscheduled emergency dam release would not be reflected
in the system until the next manual update.

**How it is handled:** The dashboard displays the timestamp of the last
dam data update. Dam storage is one component of the composite risk
score — the system does not claim to predict dam operator decisions.

**Declared in interface:** "Dam storage level from last known report —
not a live reading. Unscheduled releases are not reflected until manually
updated."

---

## Soil Moisture Resolution

**Limitation:** NASA SMAP soil moisture data has 36km resolution.
One soil moisture value covers an entire city catchment area.

**Impact:** Local variation in soil saturation within a catchment is
not captured. A recently paved area and an adjacent field have the same
runoff multiplier applied.

**How it is handled:** The runoff multiplier is labelled as a catchment
average in all outputs. Where SMAP data is unavailable, a conservative
default of 1.3 is applied and declared.

---

## Network Reliability During Flood Events

**Limitation:** Mobile network congestion increases during flood
emergencies — precisely when alert delivery is most critical. SMS
delivery is not guaranteed during extreme network stress.

**How it is handled:**
- Retry logic: 3 attempts per alert, 5-minute delay between retries
- SMS is primary (more reliable than data-dependent WhatsApp)
- USSD (Sprint 8) provides a zero-data fallback for critical alerts
- Official dashboard caches last state locally — usable when API is unreachable
- All stale data is displayed with a visible timestamp and "last known state" label

---

## OSM Coverage Gaps

**Limitation:** OpenStreetMap coverage of informal settlements in Nairobi
is incomplete. Schools, health facilities, markets, and informal
footbridges may not be mapped in OSM.

**Impact:** "Mapped destinations near crossing" may omit significant
facilities. Informal crossing detection from OSM alone will miss crossings.

**How it is handled:**
- Mapped destinations are labelled "mapped destinations — OSM coverage
  partial in informal areas, not exhaustive"
- Informal crossing detection supplements OSM with satellite-derived
  candidate identification
- Community mapping partnerships (Map Kibera model) are the long-term
  solution — planned for post-hackathon engagement
