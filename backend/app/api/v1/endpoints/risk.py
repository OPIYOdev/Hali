from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.db.session import get_db

router = APIRouter()


@router.get("/segments")
def get_risk_segments(db: Session = Depends(get_db)):
    """
    Returns current risk level for all river segments.
    Used by dashboard map to colour river lines.

    Response includes:
      - risk_level: LOW | MEDIUM | HIGH | CRITICAL
      - risk_score: 0.0 to 1.0
      - component breakdown
      - last_updated timestamp
      - data_age_minutes: how stale the data is
    """
    rows = db.execute(
        text("""
            SELECT
                rs.id,
                rs.name,
                rs.river,
                ST_AsGeoJSON(rs.geometry) AS geometry_geojson,
                rs.current_risk_level,
                rs.current_risk_score,
                rs.last_updated,
                EXTRACT(EPOCH FROM (NOW() - rs.last_updated)) / 60 AS data_age_minutes,
                gr.bank_fill_ratio,
                gr.stage_m,
                gr.source AS gauge_source
            FROM river_segments rs
            LEFT JOIN gauge_readings gr ON gr.station_id = rs.upstream_station_id
                AND gr.recorded_at = (
                    SELECT MAX(recorded_at) FROM gauge_readings
                    WHERE station_id = rs.upstream_station_id
                )
            ORDER BY rs.current_risk_score DESC NULLS LAST
        """)
    ).fetchall()

    features = []
    for row in rows:
        import json
        features.append({
            "type": "Feature",
            "geometry": json.loads(row.geometry_geojson) if row.geometry_geojson else None,
            "properties": {
                "id": row.id,
                "name": row.name,
                "river": row.river,
                "risk_level": row.current_risk_level or "UNKNOWN",
                "risk_score": row.current_risk_score,
                "last_updated": row.last_updated.isoformat() if row.last_updated else None,
                "data_age_minutes": round(row.data_age_minutes, 1) if row.data_age_minutes else None,
                "bank_fill_ratio": row.bank_fill_ratio,
                "stage_m": row.stage_m,
                "gauge_source": row.gauge_source,
                "data_disclaimer": (
                    "Risk level computed from gauge readings, rainfall accumulation, "
                    "soil moisture, and dam storage. See /api/v1/risk/segments/{id}/detail "
                    "for component breakdown."
                ),
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
        "count": len(features),
    }


@router.get("/segments/{segment_id}/detail")
def get_segment_detail(segment_id: int, db: Session = Depends(get_db)):
    """Full component breakdown for a single river segment."""
    from sqlalchemy import text

    row = db.execute(
        text("""
            SELECT
                rs.*,
                ST_AsGeoJSON(rs.geometry) AS geometry_geojson,
                ST_AsGeoJSON(rs.catchment_boundary) AS catchment_geojson,
                gr.stage_m, gr.bank_fill_ratio, gr.risk_level AS gauge_risk_level,
                gr.source AS gauge_source, gr.recorded_at AS gauge_recorded_at,
                rr.mm_1h, rr.mm_6h, rr.mm_24h, rr.source AS rain_source,
                sm.moisture_fraction, sm.runoff_multiplier,
                dr.storage_pct AS dam_storage_pct
            FROM river_segments rs
            LEFT JOIN gauge_readings gr ON gr.station_id = rs.upstream_station_id
                AND gr.recorded_at = (SELECT MAX(recorded_at) FROM gauge_readings WHERE station_id = rs.upstream_station_id)
            LEFT JOIN rainfall_readings rr ON rr.catchment_id = rs.id
                AND rr.recorded_at = (SELECT MAX(recorded_at) FROM rainfall_readings WHERE catchment_id = rs.id)
            LEFT JOIN soil_moisture_readings sm ON sm.catchment_id = rs.id
                AND sm.recorded_at = (SELECT MAX(recorded_at) FROM soil_moisture_readings WHERE catchment_id = rs.id)
            LEFT JOIN dams d ON d.river = rs.river
            LEFT JOIN dam_readings dr ON dr.dam_id = d.id
                AND dr.recorded_at = (SELECT MAX(recorded_at) FROM dam_readings WHERE dam_id = d.id)
            WHERE rs.id = :sid
        """),
        {"sid": segment_id},
    ).fetchone()

    if not row:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Segment not found")

    import json
    return {
        "id": row.id,
        "name": row.name,
        "river": row.river,
        "risk_level": row.current_risk_level,
        "risk_score": row.current_risk_score,
        "last_updated": row.last_updated.isoformat() if row.last_updated else None,
        "components": {
            "gauge": {
                "stage_m": row.stage_m,
                "bank_fill_ratio": row.bank_fill_ratio,
                "risk_level": row.gauge_risk_level,
                "source": row.gauge_source,
                "recorded_at": row.gauge_recorded_at.isoformat() if row.gauge_recorded_at else None,
            },
            "rainfall": {
                "mm_1h": row.mm_1h,
                "mm_6h": row.mm_6h,
                "mm_24h": row.mm_24h,
                "source": row.rain_source,
            },
            "soil_moisture": {
                "moisture_fraction": row.moisture_fraction,
                "runoff_multiplier": row.runoff_multiplier,
                "basis": "nasa_smap_36km_composite" if row.moisture_fraction else "default_1.3_assumption",
            },
            "dam": {
                "storage_pct": row.dam_storage_pct,
            },
        },
    }
