from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.db.session import get_db

router = APIRouter()


@router.get("/log")
def get_alert_log(limit: int = 100, db: Session = Depends(get_db)):
    """Return recent alert dispatch log for monitoring."""
    rows = db.execute(
        text("""
            SELECT adl.*, cp.name AS crossing_name
            FROM alert_dispatch_log adl
            LEFT JOIN crossing_points cp ON cp.id = adl.crossing_id
            ORDER BY adl.dispatched_at DESC
            LIMIT :limit
        """),
        {"limit": limit},
    ).fetchall()

    return {"alerts": [dict(r._mapping) for r in rows], "count": len(rows)}


@router.get("/registrations/count")
def get_registration_count(db: Session = Depends(get_db)):
    """Return total active alert registrations by channel."""
    rows = db.execute(
        text("""
            SELECT channel, COUNT(*) AS count
            FROM alert_registrations
            WHERE active = TRUE
            GROUP BY channel
        """)
    ).fetchall()

    return {"registrations": {r.channel: r.count for r in rows}}
