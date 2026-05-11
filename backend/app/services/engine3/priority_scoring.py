"""
Engine 3 — Infrastructure Priority Scoring

Ranks all crossing points by infrastructure need.
Produces a priority score (0-100) per crossing from four components:

  1. Crossing demand score    (weight: 0.35)
     Population within 500m × isolation factor
     Isolation = inverse of distance to nearest alternative crossing
     Higher isolation = higher demand score

  2. Closure frequency score  (weight: 0.25)
     Count of CAUTION/DO_NOT_CROSS/DESTROYED status events per season
     Derived from crossing_status_log

  3. Incident severity score  (weight: 0.20)
     Sum of weighted severity: fatality=10, injury=5, near_miss=2
     From crossing_incidents table (documented incidents only)

  4. Structure adequacy score (weight: 0.20)
     none=100, informal=80, ford=60, footbridge=30, bridge=0

DECLARED LIMITATION:
  Weights (0.35/0.25/0.20/0.20) are provisional.
  They are stored in the database with each snapshot so county engineers
  can see and challenge the formula. Adjustable via admin API in Sprint 8.

  Priority score is a decision-support tool for infrastructure investment
  prioritisation. It is NOT a substitute for engineering assessment.
"""

from datetime import datetime, timezone, date
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.constants import (
    PRIORITY_WEIGHTS,
    INCIDENT_SEVERITY_WEIGHTS,
    STRUCTURE_ADEQUACY_SCORES,
    StructureType,
    StructureRecommendation,
    IncidentSeverity,
)
from app.core.logging import logger
from app.models.models import CrossingPoint


def compute_demand_score(pop_500m_est: Optional[int], dist_to_nearest_alt_m: Optional[float]) -> float:
    """
    Crossing demand score: population × isolation factor, normalised to 0-100.

    Isolation factor = 1 / max(dist_to_nearest_alt_m, 100)
    Floor of 100m prevents division by near-zero for adjacent crossings.

    Raw score normalised against a reference of 20,000 people × 1/500m isolation.
    This reference represents a high-demand informal settlement crossing
    with no nearby alternative — calibrated to Nairobi context.
    """
    if pop_500m_est is None or pop_500m_est <= 0:
        return 0.0

    dist = max(dist_to_nearest_alt_m or 500.0, 100.0)
    isolation_factor = 1.0 / dist

    raw_score = pop_500m_est * isolation_factor

    # Normalisation reference: 20,000 people, 500m to nearest alt
    reference = 20000 * (1.0 / 500.0)
    normalised = min(raw_score / reference * 100, 100.0)

    return round(normalised, 2)


def compute_closure_frequency_score(db: Session, crossing_id: int, season_year: Optional[int] = None) -> float:
    """
    Closure frequency score: count of at-risk status events this rainy season.
    Nairobi rainy seasons: March-May (long rains), October-December (short rains).
    If season_year not specified, uses current calendar year.

    Normalised: 30+ closure events = score of 100 (very frequent closures).
    """
    year = season_year or datetime.now(timezone.utc).year

    row = db.execute(
        text("""
            SELECT COUNT(*) AS closure_count
            FROM crossing_status_log
            WHERE crossing_id = :cid
            AND status IN ('caution', 'do_not_cross', 'destroyed')
            AND EXTRACT(YEAR FROM recorded_at) = :year
        """),
        {"cid": crossing_id, "year": year},
    ).fetchone()

    closure_count = row.closure_count if row else 0
    # Normalise: 30 events = 100 score
    score = min(closure_count / 30.0 * 100, 100.0)
    return round(score, 2)


def compute_incident_severity_score(db: Session, crossing_id: int) -> float:
    """
    Incident severity score from crossing_incidents table.
    Weights: fatality=10, injury=5, near_miss=2 (from constants.py).
    Capped at 100.

    Note: 'documented incidents' — actual events likely exceed recorded count.
    This limitation is declared in all outputs that reference this score.
    """
    rows = db.execute(
        text("""
            SELECT severity, fatality_count
            FROM crossing_incidents
            WHERE crossing_id = :cid
        """),
        {"cid": crossing_id},
    ).fetchall()

    total_weight = 0.0
    for row in rows:
        severity = IncidentSeverity(row.severity) if row.severity in [s.value for s in IncidentSeverity] else None
        if severity:
            weight = INCIDENT_SEVERITY_WEIGHTS[severity]
            # Additional weight for fatality count
            if severity == IncidentSeverity.FATALITY and row.fatality_count:
                weight = weight * max(1, row.fatality_count)
            total_weight += weight

    return round(min(total_weight, 100.0), 2)


def compute_structure_adequacy_score(structure_type: str) -> float:
    """
    Structure adequacy score: no structure = 100 (highest need), adequate bridge = 0.
    Direct lookup from STRUCTURE_ADEQUACY_SCORES in constants.py.
    """
    try:
        stype = StructureType(structure_type)
        return float(STRUCTURE_ADEQUACY_SCORES.get(stype, 50.0))
    except ValueError:
        return 50.0  # unknown type — mid-range default


def recommend_structure_type(
    river_width_max_m: Optional[float],
    demand_score: float,
) -> str:
    """
    Recommend structure type based on river width and demand score.
    Decision rules from Technical Guide Section 5.5.

    DECLARED LIMITATION:
    This is a prioritisation recommendation, not an engineering specification.
    Structural engineering validation is required before construction.
    River width from Sentinel-2 at 10m resolution — reported as range;
    upper bound used for conservative (safer) structure sizing.
    """
    width = river_width_max_m or 4.0  # default if unmeasured

    if width < 4.0:
        return StructureRecommendation.CULVERT.value

    if 4.0 <= width < 8.0:
        if demand_score < 50:
            return StructureRecommendation.FOOTBRIDGE_SINGLE_SPAN.value
        else:
            return StructureRecommendation.VEHICULAR_LIGHT.value

    if 8.0 <= width < 15.0:
        return StructureRecommendation.VEHICULAR_SINGLE_SPAN.value

    return StructureRecommendation.REFER_TO_ENGINEER.value


def compute_priority_score(db: Session, crossing: CrossingPoint) -> dict:
    """
    Compute composite priority score for a crossing point.
    Returns dict with all component scores, final score, and weights used.
    Writes result to crossing_points.priority_score and priority_snapshots.
    """
    demand = compute_demand_score(crossing.pop_500m_est, crossing.dist_to_nearest_alt_m)
    closure_freq = compute_closure_frequency_score(db, crossing.id)
    incident = compute_incident_severity_score(db, crossing.id)
    structure = compute_structure_adequacy_score(crossing.structure_type)

    weights = PRIORITY_WEIGHTS
    composite = (
        weights["demand"] * demand
        + weights["closure_frequency"] * closure_freq
        + weights["incident_severity"] * incident
        + weights["structure_adequacy"] * structure
    )

    structure_rec = recommend_structure_type(crossing.river_width_max_m, demand)

    result = {
        "crossing_id": crossing.id,
        "demand_score": demand,
        "closure_freq_score": closure_freq,
        "incident_score": incident,
        "structure_score": structure,
        "priority_score": round(composite, 2),
        "structure_recommendation": structure_rec,
        "weights_used": weights,
        "scored_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": (
            "Weights are provisional — see docs/assumptions/priority_weights.md. "
            "Documented incidents likely undercount actual events. "
            "Structure recommendation requires structural engineering validation."
        ),
    }

    # Update crossing record
    crossing.priority_score = round(composite, 2)
    crossing.structure_recommendation = structure_rec

    # Write snapshot
    db.execute(
        text("""
            INSERT INTO priority_snapshots
              (crossing_id, snapshot_date, priority_score, demand_score,
               closure_freq_score, incident_score, structure_score, weights_used)
            VALUES
              (:crossing_id, :snapshot_date, :priority_score, :demand_score,
               :closure_freq_score, :incident_score, :structure_score, :weights_used)
        """),
        {
            "crossing_id": crossing.id,
            "snapshot_date": date.today(),
            "priority_score": round(composite, 2),
            "demand_score": demand,
            "closure_freq_score": closure_freq,
            "incident_score": incident,
            "structure_score": structure,
            "weights_used": str(weights),
        },
    )

    db.commit()

    logger.info(
        "Priority score computed",
        crossing_id=crossing.id,
        name=crossing.name,
        priority_score=round(composite, 2),
        structure_recommendation=structure_rec,
    )

    return result


def update_all_priority_scores(db: Session) -> list[dict]:
    """Recompute priority scores for all crossing points. Run on daily schedule."""
    crossings = db.query(CrossingPoint).all()
    return [compute_priority_score(db, c) for c in crossings]
