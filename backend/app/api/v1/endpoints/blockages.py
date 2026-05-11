from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
import json

from app.db.session import get_db

router = APIRouter()


@router.get("")
def get_blockage_candidates(
    status: str = "unverified",
    min_confidence: float = 0.75,
    db: Session = Depends(get_db),
):
    """
    Returns probable waterway blockage candidates for field verification.
    All candidates are labelled as UNVERIFIED until a field team confirms.

    Confidence score threshold default: 0.75 (from constants.py)
    """
    rows = db.execute(
        text("""
            SELECT
                id,
                ST_AsGeoJSON(location) AS location_geojson,
                waterway_ref,
                segment_id,
                detected_at,
                confidence_score,
                sentinel2_date,
                status,
                verified_at,
                verified_by
            FROM blockage_candidates
            WHERE (:status = 'all' OR status = :status)
            AND confidence_score >= :min_confidence
            ORDER BY confidence_score DESC, detected_at DESC
        """),
        {"status": status, "min_confidence": min_confidence},
    ).fetchall()

    features = []
    for row in rows:
        features.append({
            "type": "Feature",
            "geometry": json.loads(row.location_geojson) if row.location_geojson else None,
            "properties": {
                "id": row.id,
                "waterway_ref": row.waterway_ref,
                "confidence_score": row.confidence_score,
                "sentinel2_date": str(row.sentinel2_date) if row.sentinel2_date else None,
                "status": row.status,
                "verified_at": row.verified_at.isoformat() if row.verified_at else None,
                "verified_by": row.verified_by,
                "disclaimer": (
                    "Probable blockage — field verification required. "
                    "System never confirms a blockage autonomously."
                ),
            },
        })

    return {
        "type": "FeatureCollection",
        "features": features,
        "count": len(features),
        "confidence_threshold": min_confidence,
    }


@router.post("/{blockage_id}/verify")
def verify_blockage(
    blockage_id: int,
    verification_status: str,
    verified_by: str,
    notes: str = "",
    db: Session = Depends(get_db),
):
    """
    Field team marks a blockage candidate as:
      confirmed     — blockage exists, cleared or not
      cleared       — blockage removed by field crew
      false_positive — no blockage found at this location
    """
    valid_statuses = ["confirmed", "cleared", "false_positive"]
    if verification_status not in valid_statuses:
        raise HTTPException(
            status_code=400,
            detail=f"verification_status must be one of: {valid_statuses}",
        )

    from datetime import datetime, timezone
    db.execute(
        text("""
            UPDATE blockage_candidates
            SET status = :status,
                verified_at = :now,
                verified_by = :by,
                verification_notes = :notes
            WHERE id = :id
        """),
        {
            "status": verification_status,
            "now": datetime.now(timezone.utc),
            "by": verified_by,
            "notes": notes,
            "id": blockage_id,
        },
    )
    db.commit()

    return {"id": blockage_id, "status": verification_status, "verified_by": verified_by}
