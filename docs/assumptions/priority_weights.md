# Infrastructure Priority Score — Weight Assumptions

## Current weights (provisional)

| Component            | Weight | Rationale |
|----------------------|--------|-----------|
| Crossing demand      | 0.35   | Population at risk is the primary humanitarian driver |
| Closure frequency    | 0.25   | Repeated closures confirm the problem is structural, not a one-off |
| Incident severity    | 0.20   | Documented harm justifies urgent intervention |
| Structure adequacy   | 0.20   | No structure is an objective gap regardless of current usage |

## Status: PROVISIONAL

These weights have not been validated with Nairobi City County engineers
or community stakeholders. They represent a reasonable starting allocation
based on humanitarian infrastructure literature.

## How weights are stored

Every priority snapshot written to `priority_snapshots.weights_used` records
the exact weights used at the time of scoring. This means:
- Historical scores are reproducible
- Changes to weights do not retroactively alter past records
- County engineers can audit the formula that produced any score

## Review process (planned)

Before operational deployment, weights should be reviewed with:
1. Nairobi City County Department of Roads and Infrastructure
2. Kenya Red Cross emergency response coordinators
3. Community representatives from affected settlements

The weight configuration will be exposed as an admin-adjustable parameter
in Sprint 8 so county engineers can modify priorities without code changes.

## Sensitivity analysis

A ±10% change in any single weight changes the ranking of a given crossing
by at most 2-3 positions in a typical dataset. The top-ranked crossings
(those with extreme scores across all components) are robust to weight changes.

## Declared limitation

Priority scores are a decision-support tool for infrastructure investment
prioritisation. They are NOT a substitute for site engineering assessment.
Structure recommendations require structural engineering validation before
any construction proceeds.
