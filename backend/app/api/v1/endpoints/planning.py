# planning.py
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.db.session import get_db

router = APIRouter()


@router.get("/priority")
def get_infrastructure_priority(
    min_score: float = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
):
    """
    Returns crossing points ranked by infrastructure priority score.
    Used by planning map and county export.

    Includes structure type recommendation and score component breakdown.
    """
    rows = db.execute(
        text("""
            SELECT
                cp.id, cp.name, cp.river, cp.structure_type,
                ST_AsGeoJSON(cp.location) AS location_geojson,
                cp.river_width_min_m, cp.river_width_max_m,
                cp.pop_500m_est, cp.dist_to_nearest_alt_m,
                cp.priority_score, cp.structure_recommendation,
                COUNT(ci.id) AS incident_count,
                SUM(CASE WHEN ci.severity = 'fatality' THEN 1 ELSE 0 END) AS fatality_count,
                COUNT(CASE WHEN csl.status IN ('caution','do_not_cross','destroyed')
                    AND EXTRACT(YEAR FROM csl.recorded_at) = EXTRACT(YEAR FROM NOW())
                    THEN 1 END) AS closures_this_year
            FROM crossing_points cp
            LEFT JOIN crossing_incidents ci ON ci.crossing_id = cp.id
            LEFT JOIN crossing_status_log csl ON csl.crossing_id = cp.id
            WHERE cp.priority_score >= :min_score OR cp.priority_score IS NULL
            GROUP BY cp.id
            ORDER BY cp.priority_score DESC NULLS LAST
            LIMIT :limit
        """),
        {"min_score": min_score, "limit": limit},
    ).fetchall()

    import json
    return {
        "crossings": [
            {
                "id": r.id,
                "name": r.name,
                "river": r.river,
                "structure_type": r.structure_type,
                "location": json.loads(r.location_geojson) if r.location_geojson else None,
                "river_width_range_m": f"{r.river_width_min_m}–{r.river_width_max_m}"
                    if r.river_width_min_m and r.river_width_max_m else "unmeasured",
                "river_width_basis": "sentinel2_10m_pixel_measurement",
                "pop_500m_est": r.pop_500m_est,
                "pop_500m_basis": "worldpop_2020_constrained_100m",
                "dist_to_nearest_alt_m": r.dist_to_nearest_alt_m,
                "priority_score": r.priority_score,
                "structure_recommendation": r.structure_recommendation,
                "structure_recommendation_disclaimer": (
                    "Structural engineering validation required before construction."
                ),
                "closures_this_year": r.closures_this_year or 0,
                "documented_incident_count": r.incident_count or 0,
                "documented_fatality_count": r.fatality_count or 0,
                "incident_note": "Documented incidents likely undercount actual events",
            }
            for r in rows
        ],
        "count": len(rows),
        "weights_disclosure": {
            "demand": 0.35,
            "closure_frequency": 0.25,
            "incident_severity": 0.20,
            "structure_adequacy": 0.20,
            "note": "Weights are provisional — see docs/assumptions/priority_weights.md",
        },
    }
