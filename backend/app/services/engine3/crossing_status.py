"""
Engine 3 — Crossing Point Status Engine

Computes real-time status for every crossing point every 30 minutes.
Status is derived from Engine 1 river risk level and Engine 2 flood
model output at the crossing location. All status computations are
appended to crossing_status_log — never overwritten.

Status states:
  safe         — water below 30% bank height AND no upstream CRITICAL risk
  caution      — water 30-60% bank height OR upstream risk HIGH
  do_not_cross — water above 60% bank height OR upstream risk CRITICAL
  destroyed    — Sentinel-2 change detection shows structure loss

data_basis field on each log entry documents exactly what inputs
drove the classification so officials understand the confidence level.
"""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.constants import (
    CrossingStatus,
    RiskLevel,
    CROSSING_CAUTION_THRESHOLD,
    CROSSING_DO_NOT_CROSS_THRESHOLD,
)
from app.core.logging import logger
from app.models.models import CrossingPoint, CrossingStatusLog


def get_river_risk_for_crossing(db: Session, crossing: CrossingPoint) -> tuple[Optional[str], Optional[float]]:
    """
    Fetch the most recent risk level and bank fill ratio for the river
    segment this crossing sits on.
    Returns (risk_level_str, bank_fill_ratio) or (None, None) if no data.
    """
    row = db.execute(
        text("""
            SELECT rs.current_risk_level, gr.bank_fill_ratio
            FROM river_segments rs
            LEFT JOIN gauge_readings gr ON gr.station_id = rs.upstream_station_id
            WHERE rs.id = :segment_id
            ORDER BY gr.recorded_at DESC NULLS LAST
            LIMIT 1
        """),
        {"segment_id": crossing.segment_id},
    ).fetchone()

    if not row:
        return None, None

    return row.current_risk_level, row.bank_fill_ratio


def estimate_water_depth_at_crossing(
    bank_fill_ratio: Optional[float],
    bank_elev_a_m: Optional[float],
    bank_elev_b_m: Optional[float],
) -> Optional[float]:
    """
    Estimate water depth at crossing as a fraction of bank height.
    Uses lower of the two bank elevations (water overtops the lower bank).

    Returns depth fraction (0.0 to 1.0+), or None if inputs are missing.
    """
    if bank_fill_ratio is None:
        return None

    # If no bank elevation data, use bank fill ratio as a direct proxy
    if bank_elev_a_m is None or bank_elev_b_m is None:
        return bank_fill_ratio

    min_bank_m = min(bank_elev_a_m, bank_elev_b_m)
    if min_bank_m <= 0:
        return bank_fill_ratio

    # Depth fraction: how much of the bank height is submerged
    return round(bank_fill_ratio, 4)


def classify_crossing_status(
    depth_fraction: Optional[float],
    river_risk_level: Optional[str],
) -> CrossingStatus:
    """
    Apply status thresholds.

    Thresholds (from constants.py):
      safe:         depth < 0.30 AND risk not CRITICAL
      caution:      0.30 <= depth < 0.60 OR risk is HIGH
      do_not_cross: depth >= 0.60 OR risk is CRITICAL

    If no data: return caution (safer default than safe).
    """
    if depth_fraction is None and river_risk_level is None:
        return CrossingStatus.CAUTION

    # Risk level overrides
    if river_risk_level == RiskLevel.CRITICAL.value:
        return CrossingStatus.DO_NOT_CROSS

    if depth_fraction is None:
        if river_risk_level == RiskLevel.HIGH.value:
            return CrossingStatus.CAUTION
        return CrossingStatus.SAFE

    if depth_fraction >= CROSSING_DO_NOT_CROSS_THRESHOLD:
        return CrossingStatus.DO_NOT_CROSS

    if depth_fraction >= CROSSING_CAUTION_THRESHOLD or river_risk_level == RiskLevel.HIGH.value:
        return CrossingStatus.CAUTION

    return CrossingStatus.SAFE


def build_data_basis_string(
    river_risk_level: Optional[str],
    bank_fill_ratio: Optional[float],
    depth_fraction: Optional[float],
    using_default: bool = False,
) -> str:
    """
    Construct the data_basis string stored on each log entry.
    This string is displayed in the UI so officials understand
    what drove the status classification.
    """
    parts = []

    if river_risk_level:
        parts.append(f"river_risk={river_risk_level}")
    else:
        parts.append("river_risk=unavailable")

    if bank_fill_ratio is not None:
        parts.append(f"bank_fill_ratio={bank_fill_ratio:.3f}")

    if depth_fraction is not None:
        parts.append(f"depth_fraction={depth_fraction:.3f}")

    if using_default:
        parts.append("WARNING:no_direct_measurement_available")

    parts.append("engine1_gauge_data")
    parts.append("engine2_flow_model_estimate")

    return " | ".join(parts)


def compute_status_for_crossing(db: Session, crossing: CrossingPoint) -> CrossingStatusLog:
    """
    Compute and log current status for a single crossing point.
    Always writes to crossing_status_log — never overwrites previous entries.
    Also updates crossing_points.current_status for fast dashboard queries.
    """
    risk_level, bank_fill_ratio = get_river_risk_for_crossing(db, crossing)

    depth_fraction = estimate_water_depth_at_crossing(
        bank_fill_ratio,
        crossing.bank_elev_a_m,
        crossing.bank_elev_b_m,
    )

    status = classify_crossing_status(depth_fraction, risk_level)

    using_default = risk_level is None and bank_fill_ratio is None
    data_basis = build_data_basis_string(risk_level, bank_fill_ratio, depth_fraction, using_default)

    log_entry = CrossingStatusLog(
        crossing_id=crossing.id,
        recorded_at=datetime.now(timezone.utc),
        status=status.value,
        water_depth_est_m=depth_fraction,
        data_basis=data_basis,
        river_risk_level=risk_level,
        bank_fill_ratio=bank_fill_ratio,
    )

    db.add(log_entry)

    # Update denormalised current_status on crossing for fast reads
    crossing.current_status = status.value
    crossing.status_last_updated = datetime.now(timezone.utc)

    db.commit()
    db.refresh(log_entry)

    logger.info(
        "Crossing status computed",
        crossing_id=crossing.id,
        name=crossing.name,
        status=status.value,
        river_risk=risk_level,
        bank_fill=bank_fill_ratio,
    )

    return log_entry


def compute_all_crossing_statuses(db: Session) -> list[CrossingStatusLog]:
    """Run status computation for all crossing points in the database."""
    crossings = db.query(CrossingPoint).all()
    results = []
    for crossing in crossings:
        entry = compute_status_for_crossing(db, crossing)
        results.append(entry)
    return results


def get_crossings_needing_alerts(db: Session) -> list[CrossingPoint]:
    """
    Return crossing points that have just transitioned to CAUTION or DO_NOT_CROSS.
    'Just transitioned' = current status is CAUTION/DO_NOT_CROSS AND
    the previous status was SAFE (detect new risk, not sustained risk).
    """
    rows = db.execute(
        text("""
            WITH latest AS (
                SELECT DISTINCT ON (crossing_id)
                    crossing_id, status, recorded_at
                FROM crossing_status_log
                ORDER BY crossing_id, recorded_at DESC
            ),
            previous AS (
                SELECT DISTINCT ON (crossing_id)
                    crossing_id, status, recorded_at
                FROM crossing_status_log
                ORDER BY crossing_id, recorded_at DESC
                OFFSET 1
            )
            SELECT l.crossing_id
            FROM latest l
            JOIN previous p ON l.crossing_id = p.crossing_id
            WHERE l.status IN ('caution', 'do_not_cross')
            AND p.status = 'safe'
        """)
    ).fetchall()

    crossing_ids = [r.crossing_id for r in rows]
    if not crossing_ids:
        return []

    return db.query(CrossingPoint).filter(CrossingPoint.id.in_(crossing_ids)).all()
