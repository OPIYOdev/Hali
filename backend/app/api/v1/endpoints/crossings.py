from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
import json

from app.db.session import get_db
from app.models.models import CrossingPoint, AlertRegistration

router = APIRouter()


@router.get("")
def get_all_crossings(db: Session = Depends(get_db)):
    """
    Returns all crossing points with current status.
    Used by dashboard map crossing layer and community web page.

    Colour coding for map:
      safe         → green
      caution      → amber
      do_not_cross → red
      destroyed    → black
      unknown      → grey
    """
    rows = db.execute(
        text("""
            SELECT
                cp.*,
                ST_AsGeoJSON(cp.location) AS location_geojson,
                cp.current_status,
                cp.status_last_updated,
                EXTRACT(EPOCH FROM (NOW() - cp.status_last_updated)) / 60 AS status_age_minutes
            FROM crossing_points cp
            ORDER BY cp.priority_score DESC NULLS LAST
        """)
    ).fetchall()

    features = []
    for row in rows:
        features.append({
            "type": "Feature",
            "geometry": json.loads(row.location_geojson) if row.location_geojson else None,
            "properties": {
                "id": row.id,
                "name": row.name,
                "river": row.river,
                "structure_type": row.structure_type,
                "current_status": row.current_status or "unknown",
                "status_last_updated": row.status_last_updated.isoformat() if row.status_last_updated else None,
                "status_age_minutes": round(row.status_age_minutes, 1) if row.status_age_minutes else None,
                "priority_score": row.priority_score,
                "structure_recommendation": row.structure_recommendation,
                "pop_500m_est": row.pop_500m_est,
                "dist_to_nearest_alt_m": row.dist_to_nearest_alt_m,
            },
        })

    return {"type": "FeatureCollection", "features": features, "count": len(features)}


@router.get("/{crossing_id}")
def get_crossing_detail(crossing_id: int, db: Session = Depends(get_db)):
    """
    Full detail for a single crossing point.
    Includes status history, incident log, and infrastructure data.
    Used by dashboard crossing detail panel and planning map click.
    """
    crossing = db.query(CrossingPoint).filter(CrossingPoint.id == crossing_id).first()
    if not crossing:
        raise HTTPException(status_code=404, detail="Crossing not found")

    # Status history (last 30 entries)
    status_history = db.execute(
        text("""
            SELECT status, recorded_at, data_basis, water_depth_est_m,
                   river_risk_level, bank_fill_ratio
            FROM crossing_status_log
            WHERE crossing_id = :cid
            ORDER BY recorded_at DESC
            LIMIT 30
        """),
        {"cid": crossing_id},
    ).fetchall()

    # Incident log
    incidents = db.execute(
        text("""
            SELECT incident_date, severity, fatality_count, source, source_url, notes
            FROM crossing_incidents
            WHERE crossing_id = :cid
            ORDER BY incident_date DESC
        """),
        {"cid": crossing_id},
    ).fetchall()

    # Closure count this year
    from datetime import datetime
    current_year = datetime.utcnow().year
    closure_row = db.execute(
        text("""
            SELECT COUNT(*) AS count
            FROM crossing_status_log
            WHERE crossing_id = :cid
            AND status IN ('caution', 'do_not_cross', 'destroyed')
            AND EXTRACT(YEAR FROM recorded_at) = :year
        """),
        {"cid": crossing_id, "year": current_year},
    ).fetchone()

    return {
        "id": crossing.id,
        "name": crossing.name,
        "river": crossing.river,
        "structure_type": crossing.structure_type,
        "current_status": crossing.current_status,
        "status_last_updated": crossing.status_last_updated.isoformat() if crossing.status_last_updated else None,
        "physical": {
            "river_width_min_m": crossing.river_width_min_m,
            "river_width_max_m": crossing.river_width_max_m,
            "river_width_basis": "sentinel2_10m_pixel_measurement",
            "bank_elev_a_m": crossing.bank_elev_a_m,
            "bank_elev_b_m": crossing.bank_elev_b_m,
            "bank_elev_basis": "copernicus_dem_10m",
        },
        "demand": {
            "pop_500m_est": crossing.pop_500m_est,
            "pop_500m_basis": crossing.pop_500m_basis,
            "dist_to_nearest_alt_m": crossing.dist_to_nearest_alt_m,
            "mapped_destinations": crossing.mapped_destinations,
            "mapped_destinations_note": "OSM coverage partial in informal areas — not exhaustive",
        },
        "planning": {
            "priority_score": crossing.priority_score,
            "structure_recommendation": crossing.structure_recommendation,
            "structure_recommendation_disclaimer": (
                "Structural engineering validation required before construction. "
                "This is a prioritisation tool, not an engineering specification."
            ),
            "closure_count_this_year": closure_row.count if closure_row else 0,
        },
        "status_history": [
            {
                "status": h.status,
                "recorded_at": h.recorded_at.isoformat(),
                "data_basis": h.data_basis,
                "water_depth_est_m": h.water_depth_est_m,
            }
            for h in status_history
        ],
        "documented_incidents": [
            {
                "date": str(inc.incident_date),
                "severity": inc.severity,
                "fatality_count": inc.fatality_count,
                "source": inc.source,
                "source_url": inc.source_url,
            }
            for inc in incidents
        ],
        "incident_note": "Documented incidents only — actual events in informal settlements likely exceed recorded count",
    }


@router.post("/register")
def register_alert(
    phone_number: str,
    crossing_ids: list[int],
    channel: str = "sms",
    db: Session = Depends(get_db),
):
    """
    Register a phone number for crossing status alerts.
    Rate limited: 3 registrations per phone number per hour (enforced at nginx level).
    """
    if channel not in ("sms", "whatsapp"):
        raise HTTPException(status_code=400, detail="Channel must be 'sms' or 'whatsapp'")

    # Validate crossing IDs exist
    valid_ids = [r[0] for r in db.execute(
        text("SELECT id FROM crossing_points WHERE id = ANY(:ids)"),
        {"ids": crossing_ids},
    ).fetchall()]

    if not valid_ids:
        raise HTTPException(status_code=400, detail="No valid crossing IDs provided")

    registration = AlertRegistration(
        phone_number=phone_number,
        channel=channel,
        crossing_ids=valid_ids,
        active=True,
    )
    db.add(registration)
    db.commit()

    return {
        "registered": True,
        "phone_number": phone_number,
        "channel": channel,
        "crossing_ids": valid_ids,
        "crossings_count": len(valid_ids),
    }
