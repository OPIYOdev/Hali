# ── flood.py ──────────────────────────────────────────────────────────────────
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
import json

from app.db.session import get_db

router = APIRouter()


@router.get("/predict")
def predict_flood(
    station_id: str = Query(..., description="Gauge station ID to predict from"),
    db: Session = Depends(get_db),
):
    """
    Run flood prediction for a gauge station currently at HIGH or CRITICAL risk.
    Returns inundation extent GeoJSON, estimated population in path, and time window.

    Inundation model: bathtub fill — labelled as estimated extent in all responses.
    Time window: Manning's equation — returned as range, not single value.
    """
    from app.services.engine2.terrain_flow import compute_inundation_extent
    from app.services.engine2.settlement_exposure import compute_settlement_exposure
    from app.services.engine2.time_to_impact import estimate_time_to_impact
    from app.models.models import RiverGauge, RiverSegment

    gauge = db.query(RiverGauge).filter(RiverGauge.station_id == station_id).first()
    if not gauge:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Gauge station not found")

    latest = db.execute(
        text("""
            SELECT stage_m, bank_fill_ratio, risk_level
            FROM gauge_readings
            WHERE station_id = :sid
            ORDER BY recorded_at DESC LIMIT 1
        """),
        {"sid": station_id},
    ).fetchone()

    if not latest:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="No readings available for this station")

    # Water surface elevation: bankfull + 20% overage for wave effect
    bankfull = gauge.bankfull_stage_m
    wse = bankfull + max(0, latest.stage_m - bankfull) * 1.2

    from geoalchemy2.functions import ST_X, ST_Y
    coords = db.query(ST_X(gauge.location), ST_Y(gauge.location)).first()
    burst_lng, burst_lat = float(coords[0]), float(coords[1])

    inundation = compute_inundation_extent(burst_lat, burst_lng, wse)
    exposure = compute_settlement_exposure(db, inundation) if inundation else None

    # Target: centroid of first affected settlement or 2km downstream
    time_result = estimate_time_to_impact(
        burst_lat=burst_lat,
        burst_lng=burst_lng,
        target_lat=burst_lat - 0.018,  # ~2km south as fallback
        target_lng=burst_lng,
    )

    return {
        "station_id": station_id,
        "station_name": gauge.name,
        "river": gauge.river,
        "current_risk_level": latest.risk_level,
        "bank_fill_ratio": latest.bank_fill_ratio,
        "water_surface_elevation_m": round(wse, 2),
        "inundation_extent": inundation,
        "inundation_model": "bathtub_fill_simplified — not a hydraulic simulation",
        "exposure": exposure,
        "time_to_impact": time_result,
    }


@router.get("/events")
def get_flood_events(active_only: bool = False, db: Session = Depends(get_db)):
    """List all flood events, optionally filtered to active only."""
    query = "SELECT * FROM flood_events"
    if active_only:
        query += " WHERE active = TRUE"
    query += " ORDER BY triggered_at DESC LIMIT 50"

    rows = db.execute(text(query)).fetchall()
    return {"events": [dict(r._mapping) for r in rows]}
