from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from datetime import datetime, timezone

from app.db.session import get_db

router = APIRouter()


@router.post("")
def log_decision(
    action_taken: str,
    action_type: str = "other",
    event_id: int = None,
    crossing_id: int = None,
    taken_by: str = "anonymous",
    notes: str = "",
    db: Session = Depends(get_db),
):
    """
    Log an official's decision in response to a flood event or risk alert.
    Used by dashboard action cards — official confirms what action was taken.
    """
    db.execute(
        text("""
            INSERT INTO decision_log
              (event_id, action_taken, action_type, crossing_id, taken_at, taken_by, notes)
            VALUES
              (:event_id, :action_taken, :action_type, :crossing_id, :taken_at, :taken_by, :notes)
        """),
        {
            "event_id": event_id,
            "action_taken": action_taken,
            "action_type": action_type,
            "crossing_id": crossing_id,
            "taken_at": datetime.now(timezone.utc),
            "taken_by": taken_by,
            "notes": notes,
        },
    )
    db.commit()

    return {"logged": True, "action_taken": action_taken, "taken_by": taken_by}


@router.get("")
def get_decisions(limit: int = 50, db: Session = Depends(get_db)):
    """Return recent decision log entries for event history panel."""
    rows = db.execute(
        text("""
            SELECT dl.*, cp.name AS crossing_name
            FROM decision_log dl
            LEFT JOIN crossing_points cp ON cp.id = dl.crossing_id
            ORDER BY dl.taken_at DESC
            LIMIT :limit
        """),
        {"limit": limit},
    ).fetchall()

    return {"decisions": [dict(r._mapping) for r in rows]}
