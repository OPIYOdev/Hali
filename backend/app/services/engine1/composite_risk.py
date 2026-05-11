"""
Engine 1 — Composite Risk Score

Combines bank_fill_ratio, rainfall accumulation, soil moisture runoff
multiplier, and dam storage into a single composite risk score per
river segment. Written to river_segments.current_risk_score every cycle.

All inputs are sourced from previously ingested DB records.
No external API calls happen here — this is pure computation.
"""

from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session

from app.core.constants import RiskLevel, BANK_FILL_THRESHOLDS
from app.core.logging import logger
from app.models.models import RiverSegment, GaugeReading, DamReading


# Rainfall thresholds that contribute to risk elevation
# Source: Kenya Meteorological Department rainfall return period data
# cross-referenced against OCHA flood event records
# Marked provisional where calibration data is unavailable
RAINFALL_24H_THRESHOLDS = {
    RiskLevel.LOW: (0, 20),
    RiskLevel.MEDIUM: (20, 50),
    RiskLevel.HIGH: (50, 80),
    RiskLevel.CRITICAL: (80, float("inf")),
}

RISK_LEVEL_ORDER = [RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.CRITICAL]


def risk_level_to_score(level: RiskLevel) -> float:
    """Convert categorical risk level to numeric score 0.0-1.0."""
    scores = {
        RiskLevel.LOW: 0.25,
        RiskLevel.MEDIUM: 0.50,
        RiskLevel.HIGH: 0.75,
        RiskLevel.CRITICAL: 1.0,
    }
    return scores[level]


def elevate_risk(current: RiskLevel, by: int = 1) -> RiskLevel:
    """Elevate risk level by N tiers, capped at CRITICAL."""
    idx = RISK_LEVEL_ORDER.index(current)
    new_idx = min(idx + by, len(RISK_LEVEL_ORDER) - 1)
    return RISK_LEVEL_ORDER[new_idx]


def compute_rainfall_component(mm_24h: Optional[float]) -> RiskLevel:
    if mm_24h is None:
        return RiskLevel.LOW
    for level, (low, high) in RAINFALL_24H_THRESHOLDS.items():
        if low <= mm_24h < high:
            return level
    return RiskLevel.CRITICAL


def compute_composite_risk(
    bank_fill_ratio: float,
    runoff_multiplier: float,
    mm_24h: Optional[float],
    dam_storage_pct: Optional[float],
) -> tuple[RiskLevel, float, dict]:
    """
    Compute composite risk level and numeric score.

    Logic:
    1. Start with bank-fill ratio risk level (primary signal)
    2. Apply runoff multiplier: if saturated soil (multiplier > 1.5),
       elevate base risk by one tier
    3. If 24h rainfall pushes rainfall component above base, use rainfall level
    4. If dam storage > 85%, elevate final level by one tier

    Returns (risk_level, risk_score_0_to_1, component_breakdown_dict)
    """
    # Base from bank fill ratio
    base_level = RiskLevel.LOW
    for level, (low, high) in BANK_FILL_THRESHOLDS.items():
        if low <= bank_fill_ratio < high:
            base_level = level
            break

    # Rainfall component
    rain_level = compute_rainfall_component(mm_24h)

    # Take the higher of base and rainfall
    combined_idx = max(
        RISK_LEVEL_ORDER.index(base_level),
        RISK_LEVEL_ORDER.index(rain_level),
    )
    combined_level = RISK_LEVEL_ORDER[combined_idx]

    # Soil moisture elevation
    if runoff_multiplier >= 1.5:
        combined_level = elevate_risk(combined_level, by=1)

    # Dam storage elevation
    dam_elevated = False
    if dam_storage_pct is not None and dam_storage_pct > 85.0:
        combined_level = elevate_risk(combined_level, by=1)
        dam_elevated = True

    final_score = risk_level_to_score(combined_level)

    breakdown = {
        "bank_fill_ratio": round(bank_fill_ratio, 4),
        "bank_fill_risk_level": base_level.value,
        "rainfall_24h_mm": mm_24h,
        "rainfall_risk_level": rain_level.value,
        "runoff_multiplier": runoff_multiplier,
        "soil_elevated": runoff_multiplier >= 1.5,
        "dam_storage_pct": dam_storage_pct,
        "dam_elevated": dam_elevated,
        "final_risk_level": combined_level.value,
        "final_risk_score": final_score,
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }

    return combined_level, final_score, breakdown


def update_segment_risk(db: Session, segment: RiverSegment) -> Optional[dict]:
    """
    Pull latest ingested data for a segment and update its composite risk score.
    All inputs come from the DB — this function makes no external calls.
    """
    # Latest gauge reading for this segment's upstream station
    latest_gauge = None
    if segment.upstream_station_id:
        latest_gauge = (
            db.query(GaugeReading)
            .filter(GaugeReading.station_id == segment.upstream_station_id)
            .order_by(GaugeReading.recorded_at.desc())
            .first()
        )

    if latest_gauge is None:
        logger.warning("No gauge reading for segment — skipping composite score", segment_id=segment.id)
        return None

    bank_fill_ratio = latest_gauge.bank_fill_ratio
    runoff_multiplier = 1.3  # default — replaced by soil moisture worker when available

    # Latest rainfall for this segment (populated by rainfall worker)
    # Using raw SQL to avoid circular imports with rainfall model
    from sqlalchemy import text
    rain_row = db.execute(
        text("""
            SELECT mm_24h FROM rainfall_readings
            WHERE catchment_id = :seg_id
            ORDER BY recorded_at DESC LIMIT 1
        """),
        {"seg_id": segment.id},
    ).fetchone()
    mm_24h = rain_row.mm_24h if rain_row else None

    # Latest soil moisture multiplier
    moisture_row = db.execute(
        text("""
            SELECT runoff_multiplier FROM soil_moisture_readings
            WHERE catchment_id = :seg_id
            ORDER BY recorded_at DESC LIMIT 1
        """),
        {"seg_id": segment.id},
    ).fetchone()
    if moisture_row:
        runoff_multiplier = moisture_row.runoff_multiplier

    # Latest dam reading for any dam on this river
    dam_row = db.execute(
        text("""
            SELECT dr.storage_pct FROM dam_readings dr
            JOIN dams d ON dr.dam_id = d.id
            WHERE d.river = :river
            ORDER BY dr.recorded_at DESC LIMIT 1
        """),
        {"river": segment.river},
    ).fetchone()
    dam_storage_pct = dam_row.storage_pct if dam_row else None

    risk_level, risk_score, breakdown = compute_composite_risk(
        bank_fill_ratio=bank_fill_ratio,
        runoff_multiplier=runoff_multiplier,
        mm_24h=mm_24h,
        dam_storage_pct=dam_storage_pct,
    )

    # Update segment record
    segment.current_risk_level = risk_level.value
    segment.current_risk_score = risk_score
    segment.last_updated = datetime.now(timezone.utc)
    db.commit()

    logger.info(
        "Segment risk updated",
        segment_id=segment.id,
        river=segment.river,
        risk_level=risk_level.value,
        risk_score=risk_score,
    )

    return breakdown
